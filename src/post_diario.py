"""Entry-point do cron diário.

Este script é chamado a cada 15 min pelo GitHub Actions e processa TODOS
os canais ativos (Telegram, Facebook Page, etc.). Para cada canal:

1. Olha o relógio e decide se agora é janela de postagem (scheduler.decidir)
2. Escolhe o conteúdo (bom-dia ou receita)
3. Posta
4. Grava no histórico
5. Para Facebook Page: agenda o comentário com link pra 2-3h depois
6. Commita o histórico atualizado no git
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
from datetime import datetime, timedelta

import facebook_page_poster
import telegram_poster
from comment_queue import agendar as agendar_comentario
from facebook_page_poster import montar_comentario_pair as montar_comentario_pair_fb
from mensagens_bom_dia import mensagem_do_dia
from scheduler import (
    BOA_VISTA,
    _carregar_config,
    _carregar_historico,
    _salvar_historico,
    decidir,
    registrar_post,
)
from sitemap_reader import _enrich, get_receitas

DIAS_SEM_REPETIR_RECEITA = 30


def _slugs_postadas_recentemente(canal: str, dias: int = DIAS_SEM_REPETIR_RECEITA) -> set[str]:
    corte = datetime.now(BOA_VISTA) - timedelta(days=dias)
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


def escolher_receita(canal: str):
    receitas = get_receitas()
    if not receitas:
        raise RuntimeError("Sitemap não retornou receitas")
    recentes = _slugs_postadas_recentemente(canal)
    candidatas = [r for r in receitas if r.slug not in recentes]
    if not candidatas:
        candidatas = receitas
    return random.choice(candidatas)


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_dados(mensagem: str) -> None:
    """Commita arquivos de data/* se houve mudança."""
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


def _patch_posicao_no_historico(posicao: int | None) -> None:
    """Adiciona 'posicao' no último item do histórico (pra evitar duplicata)."""
    if posicao is None:
        return
    hist = _carregar_historico()
    if hist:
        hist[-1]["posicao"] = posicao
        _salvar_historico(hist)


def processar_telegram(decisao, *, bot_token: str, channel_id: str) -> str | None:
    """Executa a decisão do scheduler para o canal Telegram. Retorna msg de commit."""
    if decisao.tipo == "bom_dia":
        texto = mensagem_do_dia(decisao.agora_local.date())
        print(f"[telegram] bom-dia: {texto[:60]}...")
        telegram_poster.enviar_mensagem(texto, bot_token=bot_token, channel_id=channel_id)
        registrar_post("telegram", "bom_dia", texto[:60], decisao.agora_local)
        return f"bot: [telegram] bom-dia {decisao.agora_local.strftime('%Y-%m-%d')}"

    if decisao.tipo == "receita":
        receita = _enrich(escolher_receita("telegram"))
        print(f"[telegram] receita: {receita.slug}")
        telegram_poster.postar_receita(receita, bot_token=bot_token, channel_id=channel_id)
        registrar_post("telegram", "receita", receita.slug, decisao.agora_local)
        _patch_posicao_no_historico(decisao.posicao_no_dia)
        if decisao.posicao_no_dia and decisao.total_hoje:
            return f"bot: [telegram] receita {decisao.posicao_no_dia}/{decisao.total_hoje} — {receita.slug}"
        return f"bot: [telegram] receita forçada — {receita.slug}"

    return None


def _nomes_imagens_recentes(canal: str, dias: int = DIAS_SEM_REPETIR_RECEITA) -> set[str]:
    """Lê do histórico os nomes de imagens já usadas recentemente na Fanpage."""
    corte = datetime.now(BOA_VISTA) - timedelta(days=dias)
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


def processar_facebook_page(decisao, *, page_token: str, page_id: str) -> str | None:
    """Executa a decisão do scheduler para a Fanpage. Retorna msg de commit.

    Estratégia: sorteia uma imagem do banco viral no Drive, procura a
    receita correspondente no sitemap e posta o par. Isso garante que
    a foto, o caption e o link no comentário apontam para o mesmo prato.
    Fallback: receita aleatória + og:image redimensionado.
    """
    if decisao.tipo != "receita":
        return None

    todas_receitas = get_receitas()
    if not todas_receitas:
        raise RuntimeError("Sitemap não retornou receitas")

    recentes_slug = _slugs_postadas_recentemente("facebook_page")
    recentes_img = _nomes_imagens_recentes("facebook_page")

    par = facebook_page_poster.escolher_par_imagem_receita(
        todas_receitas, slugs_recentes=recentes_img,
    )

    imagem_nome = None
    if par is not None:
        img_meta, receita = par
        receita = _enrich(receita)
        print(f"[facebook_page] par: {img_meta.nome} ↔ {receita.slug}")
        resultado = facebook_page_poster.postar_par(
            receita, img_meta, page_id=page_id, page_token=page_token,
        )
        imagem_nome = img_meta.nome
    else:
        # Fallback: receita aleatória (evita recentes) + og:image resize
        candidatas = [r for r in todas_receitas if r.slug not in recentes_slug] or todas_receitas
        receita = _enrich(random.choice(candidatas))
        print(f"[facebook_page] fallback receita: {receita.slug}")
        resultado = facebook_page_poster.postar_imagem(
            receita, page_id=page_id, page_token=page_token,
        )

    post_id = resultado.get("post_id") or resultado.get("id")
    print(f"  post_id: {post_id}")

    # Busca a URL canônica (/username/posts/pfbid...) pra usar nos links
    # da Plubee. Fica mais apresentável do que o shortcut facebook.com/{id}.
    permalink_url = None
    if post_id:
        try:
            permalink_url = facebook_page_poster.obter_permalink(
                str(post_id), page_token=page_token,
            )
            if permalink_url:
                print(f"  permalink: {permalink_url}")
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: não consegui buscar permalink ({exc})")

    registrar_post("facebook_page", "receita", receita.slug, decisao.agora_local)
    _patch_posicao_no_historico(decisao.posicao_no_dia)
    # Enriquece o último item com imagem + post_id + permalink_url do FB
    # pra depois gerar o documento de links do dia pra Plubee.
    hist = _carregar_historico()
    if hist:
        if imagem_nome:
            hist[-1]["imagem"] = imagem_nome
        if post_id:
            hist[-1]["id_post_fb"] = str(post_id)
        if permalink_url:
            hist[-1]["permalink_fb"] = permalink_url
        _salvar_historico(hist)

    # Agenda o ciclo de 2 fases (anti-penalidade do Facebook):
    #   Fase 1: publica comentário SEM link logo após o post (2-5 min)
    #   Fase 2: EDITA o comentário adicionando o link 3h+ depois
    #
    # Pode ser desativado por canal via config.canais.facebook_page.agendar_primeiro_comentario = false
    # Em páginas onde o FB detecta comentário via API como bot (shadow hiding
    # mesmo sem link), desativar o agendamento força o operador humano a comentar.
    canal_cfg = _carregar_config().get("canais", {}).get("facebook_page", {})
    if canal_cfg.get("agendar_primeiro_comentario", True):
        texto_sem_link, texto_com_link = montar_comentario_pair_fb(
            receita,
            posicao_no_dia=decisao.posicao_no_dia,
            total_hoje=decisao.total_hoje,
            data_iso=decisao.agora_local.date().isoformat(),
        )
        publicar_em, editar_em = agendar_comentario(
            post_id=str(post_id),
            page_id=page_id,
            texto_sem_link=texto_sem_link,
            texto_com_link=texto_com_link,
            receita_slug=receita.slug,
        )
        print(f"  publicar sem link em: {publicar_em.strftime('%H:%M')}")
        print(f"  editar com link em:   {editar_em.strftime('%H:%M')}")
    else:
        print(f"  primeiro comentário PAUSADO no config (agendar_primeiro_comentario=false)")

    if decisao.posicao_no_dia and decisao.total_hoje:
        return (f"bot: [facebook_page] receita {decisao.posicao_no_dia}/{decisao.total_hoje}"
                f" — {receita.slug}")
    return f"bot: [facebook_page] receita forçada — {receita.slug}"


def main() -> int:
    forcar = os.environ.get("FORCAR_POST", "").strip().lower()
    forcar_canal = os.environ.get("FORCAR_CANAL", "").strip().lower()
    telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_channel = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
    fb_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    fb_page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()

    canais_pra_rodar: list[str] = []
    if not forcar_canal or forcar_canal == "telegram":
        canais_pra_rodar.append("telegram")
    if not forcar_canal or forcar_canal == "facebook_page":
        canais_pra_rodar.append("facebook_page")

    mensagens_commit: list[str] = []

    for canal in canais_pra_rodar:
        print(f"\n=== Canal: {canal} ===")
        decisao = decidir(canal=canal)
        print(f"Agora (BV): {decisao.agora_local.strftime('%Y-%m-%d %H:%M')}")
        print(f"Decisão: {decisao.tipo} — {decisao.motivo}")

        if forcar in {"bom_dia", "receita"}:
            if forcar == "bom_dia" and canal == "facebook_page":
                print("  (FB Page não tem bom-dia; ignorando forçar=bom_dia)")
                continue
            print(f"  ⚠️ FORCAR_POST={forcar} — ignorando janela")
            decisao.tipo = forcar  # type: ignore[assignment]

        if decisao.tipo == "nada":
            continue

        try:
            if canal == "telegram":
                if not telegram_token or not telegram_channel:
                    print("  Telegram token/channel ausente, pulando.")
                    continue
                msg = processar_telegram(
                    decisao, bot_token=telegram_token, channel_id=telegram_channel,
                )
            elif canal == "facebook_page":
                if not fb_token or not fb_page_id:
                    print("  Facebook token/page_id ausente, pulando.")
                    continue
                msg = processar_facebook_page(
                    decisao, page_token=fb_token, page_id=fb_page_id,
                )
            else:
                continue
            if msg:
                mensagens_commit.append(msg)
        except Exception as exc:  # noqa: BLE001
            print(f"  ERRO ao postar em {canal}: {exc}")

    if mensagens_commit:
        commit_dados("\n\n".join(mensagens_commit))
    else:
        print("\nNenhum post realizado neste run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
