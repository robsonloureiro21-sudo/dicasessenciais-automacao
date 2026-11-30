"""Modo assistente: prepara o post da Fanpage e envia pro Telegram pessoal.

O Facebook faz shadow hide em posts via API que recebem comentário automático
(API). Nessa página nova (Receitas da Laura) a estratégia é fazer TUDO manual
na fase de aquecimento: publicar, curtir, comentar e editar.

Esse script faz o trabalho "braçal" automatizado — escolhe imagem do banco
viral no Drive, acha a receita correspondente, gera caption e primeiro
comentário, e empacota tudo pro Robson no Telegram pessoal. Daí ele só baixa
a foto e publica manualmente.

Requer:
    TELEGRAM_BOT_TOKEN         — mesmo bot do canal público
    TELEGRAM_CHAT_ID_PESSOAL   — chat_id do Robson com o bot (privado)
    GOOGLE_DRIVE_CREDENTIALS_JSON  — service account do banco de imagens

Opcional:
    DRY_RUN=1                  — mostra tudo no stdout, não envia Telegram
"""
from __future__ import annotations

import io
import os
import random
import subprocess
import sys
from datetime import datetime, timedelta

import facebook_page_poster
import telegram_poster
from drive_images import baixar_imagem as _drive_baixar
from image_utils import preparar_para_fanpage
from scheduler import (
    BOA_VISTA,
    _carregar_historico,
    _salvar_historico,
    registrar_post,
)
from sitemap_reader import _enrich, get_receitas

DIAS_SEM_REPETIR = 30


def _slugs_postadas_recentemente(canal: str = "facebook_page") -> set[str]:
    corte = datetime.now(BOA_VISTA) - timedelta(days=DIAS_SEM_REPETIR)
    out: set[str] = set()
    for h in _carregar_historico():
        if h.get("canal") != canal or h.get("tipo") != "receita":
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(BOA_VISTA)
        except (ValueError, KeyError):
            continue
        if quando >= corte:
            out.add(h.get("id", ""))
    return out


def _nomes_imagens_recentes(canal: str = "facebook_page") -> set[str]:
    corte = datetime.now(BOA_VISTA) - timedelta(days=DIAS_SEM_REPETIR)
    nomes: set[str] = set()
    for h in _carregar_historico():
        if h.get("canal") != canal:
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(BOA_VISTA)
        except (ValueError, KeyError):
            continue
        if quando < corte:
            continue
        nome = h.get("imagem") or ""
        if nome:
            nomes.add(nome.rsplit(".", 1)[0])
    return nomes


def _enviar_foto_privada(
    bytes_img: bytes,
    nome_img: str,
    mime_img: str,
    caption_curto: str,
    *,
    bot_token: str,
    chat_id: str,
) -> dict:
    """Envia a foto pro chat pessoal via sendPhoto (multipart)."""
    import requests

    url = telegram_poster.TG_API.format(token=bot_token, method="sendPhoto")
    payload = {
        "chat_id": chat_id,
        "caption": caption_curto,
        "parse_mode": "Markdown",
    }
    arquivos = {"photo": (nome_img, io.BytesIO(bytes_img), mime_img)}
    resp = requests.post(url, data=payload, files=arquivos, timeout=60)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram rejeitou foto: {data}")
    return data


def _montar_instrucoes(
    receita, imagem_nome: str, caption_fb: str, comentario_sem_link: str, link_do_comentario: str,
) -> str:
    """Monta a mensagem de texto com o passo-a-passo pro Robson."""
    agora = datetime.now(BOA_VISTA)
    hora_comentario = (agora + timedelta(hours=3)).strftime("%H:%M")
    return (
        f"📋 *PASSO A PASSO — publique manual na Fanpage*\n\n"
        f"🍰 Receita: _{receita.titulo}_\n"
        f"🖼️ Imagem: `{imagem_nome}`\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"1️⃣ *Baixa a foto acima* (clique longo → Salvar)\n\n"
        f"2️⃣ *Publica na Fanpage* (Inspire Sabor & Vida) com essa legenda:\n"
        f"```\n{caption_fb}\n```\n\n"
        f"3️⃣ *Curte o próprio post* (👍)\n\n"
        f"4️⃣ *Comenta no post* (sem link ainda):\n"
        f"```\n{comentario_sem_link}\n```\n\n"
        f"5️⃣ *Depois das {hora_comentario}* edita o comentário e cola esse link:\n"
        f"`{link_do_comentario}`\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"🤖 _Lead capture via API continua rodando — DM automática segue firme._"
    )


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_dados(mensagem: str) -> None:
    _run_git("config", "user.email", "actions@github.com")
    _run_git("config", "user.name", "Laura Schmidt Bot")
    _run_git("add", "data/")
    code, out = _run_git("status", "--porcelain", "data/")
    if code != 0 or not out:
        return
    code, out = _run_git("commit", "-m", mensagem)
    if code != 0:
        print(f"falha ao commitar: {out}")
        return
    code, out = _run_git("push")
    if code != 0:
        print(f"falha ao fazer push: {out}")


def main() -> int:
    dry = os.environ.get("DRY_RUN", "").strip() in {"1", "true", "yes"}
    ignorar_recentes = os.environ.get("IGNORAR_RECENTES", "").strip() in {"1", "true", "yes"}
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_pessoal = os.environ.get("TELEGRAM_CHAT_ID_PESSOAL", "").strip()

    if not dry and (not bot_token or not chat_pessoal):
        print(
            "ERRO: defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID_PESSOAL.",
            file=sys.stderr,
        )
        return 2

    print("Lendo receitas...")
    todas_receitas = get_receitas()
    if not todas_receitas:
        print("ERRO: sitemap sem receitas", file=sys.stderr)
        return 3

    if ignorar_recentes:
        recentes_img: set[str] = set()
        print("⚠️ IGNORAR_RECENTES=1 — aceita reusar imagem do banco")
    else:
        recentes_img = _nomes_imagens_recentes("facebook_page")
        print(f"Imagens recentes a evitar: {len(recentes_img)}")

    par = facebook_page_poster.escolher_par_imagem_receita(
        todas_receitas, slugs_recentes=recentes_img,
    )

    usando_fallback = False
    imagem_nome_registro: str  # nome pra gravar no histórico

    if par is not None:
        img_meta, receita = par
        receita = _enrich(receita)
        print(f"Par escolhido: {img_meta.nome} ↔ {receita.slug}")
        print(f"  título: {receita.titulo}")
        print(f"Baixando imagem do Drive: {img_meta.file_id}")
        bytes_img = _drive_baixar(img_meta.file_id)
        mime_img = img_meta.mime
        nome_img = img_meta.nome
        imagem_nome_registro = img_meta.nome
    else:
        # Fallback: sem par no Drive. Sorteia receita (evita slugs recentes)
        # e usa og:image do blog redimensionado pra 1080x1080.
        usando_fallback = True
        recentes_slug = _slugs_postadas_recentemente("facebook_page")
        candidatas = [
            r for r in todas_receitas if r.slug not in recentes_slug
        ] or todas_receitas
        receita = _enrich(random.choice(candidatas))
        print(f"⚠️ Fallback (sem par no Drive): {receita.slug}")
        print(f"  título: {receita.titulo}")
        if not receita.imagem:
            print(f"ERRO: receita sem og:image: {receita.url}", file=sys.stderr)
            return 4
        print(f"Baixando og:image e redimensionando...")
        imagem = preparar_para_fanpage(receita.imagem, tipo_fundo="cor_dominante")
        bytes_img = imagem.bytes
        mime_img = imagem.mime
        nome_img = imagem.nome
        imagem_nome_registro = imagem.nome

    # Gera caption e comentário usando as mesmas funções do bot original.
    # Como o Robson publica 1 por dia (posição 1 de 1), usa esses defaults.
    data_iso = datetime.now(BOA_VISTA).date().isoformat()
    caption_fb = facebook_page_poster.montar_caption(receita)
    comentario_sem_link, comentario_com_link = (
        facebook_page_poster.montar_comentario_pair(
            receita,
            posicao_no_dia=1,
            total_hoje=1,
            data_iso=data_iso,
        )
    )
    # O link que vai ser INSERIDO na edição (3h+ depois)
    link_edicao = comentario_com_link.replace(comentario_sem_link, "").strip()

    print(f"\n--- CAPTION ---\n{caption_fb}\n")
    print(f"--- COMENTÁRIO (sem link, pra postar logo após publicar) ---\n{comentario_sem_link}\n")
    print(f"--- LINK (pra editar 3h depois) ---\n{link_edicao}\n")
    print(f"Imagem: {len(bytes_img):,} bytes, {mime_img} ({nome_img})")

    if dry:
        print("\n[DRY_RUN] — não envia Telegram, não commita.")
        return 0

    # 1) Envia foto pro Telegram pessoal (caption curto: só nome do prato)
    print(f"\nEnviando foto pro chat pessoal...")
    _enviar_foto_privada(
        bytes_img,
        nome_img,
        mime_img,
        caption_curto=f"📸 *{receita.titulo}*",
        bot_token=bot_token,
        chat_id=chat_pessoal,
    )
    print("  foto enviada")

    # 2) Envia mensagem de texto com instruções
    print("Enviando instruções passo-a-passo...")
    instrucoes = _montar_instrucoes(
        receita, nome_img, caption_fb, comentario_sem_link, link_edicao,
    )
    telegram_poster.enviar_mensagem(
        instrucoes, bot_token=bot_token, channel_id=chat_pessoal,
    )
    print("  instruções enviadas")

    # 3) Registra no histórico (marca a imagem como consumida)
    registrar_post(
        "facebook_page", "receita", receita.slug, datetime.now(BOA_VISTA),
    )
    hist = _carregar_historico()
    if hist:
        hist[-1]["imagem"] = imagem_nome_registro
        hist[-1]["modo"] = "assistente"  # distingue de "bot" (API)
        if usando_fallback:
            hist[-1]["fallback"] = "og_image"
        _salvar_historico(hist)

    commit_dados(f"bot: [facebook_page assistente] preparou {receita.slug} pra post manual")

    print("\n✅ Pronto. Robson deve publicar manual na Fanpage.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
