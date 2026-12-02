"""Postador de receitas no canal Telegram.

Lê uma receita (já com título, descrição e imagem via sitemap_reader),
monta o caption formatado e posta no canal via Bot API.

Requer variáveis de ambiente:
    TELEGRAM_BOT_TOKEN   — token do @BotFather
    TELEGRAM_CHANNEL_ID  — @username público ou id numérico do canal

Uso direto (teste manual):
    python src/telegram_poster.py --latest
    python src/telegram_poster.py --slug bolo-de-chocolate
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from sitemap_reader import Receita, get_receitas

TG_API = "https://api.telegram.org/bot{token}/{method}"
HTTP_TIMEOUT = 60  # segundos; Telegram pode ficar lento em picos


def _sessao() -> requests.Session:
    """Sessão com retry automático em erros transitórios."""
    s = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=2,  # 2s, 4s, 8s, 16s entre tentativas
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


def montar_caption(r: Receita) -> str:
    """Monta a legenda da foto. Limite Telegram: 1024 caracteres.

    Observação: o link para a receita NÃO entra no caption — ele vai em um
    botão inline abaixo da mensagem (via reply_markup), que converte melhor
    que texto corrido.
    """
    partes = [f"🍰 *{_escape(r.titulo)}*"]
    if r.descricao:
        desc = r.descricao.strip()
        if desc:
            desc = desc[0].upper() + desc[1:]
        partes.append("")
        partes.append(_escape(desc))
    partes.append("")
    partes.append("#LauraSchmidt #Receitas #DicasEssenciais")
    caption = "\n".join(partes)
    if len(caption) > 1024:
        descricao_recortada = r.descricao[: max(0, 1024 - len(caption) + len(r.descricao) - 10)].rsplit(" ", 1)[0] + "..."
        r_cortada = Receita(url=r.url, titulo=r.titulo, descricao=descricao_recortada, imagem=r.imagem)
        return montar_caption(r_cortada)
    return caption


def montar_mensagem_link(r: Receita) -> str:
    """Monta o corpo da mensagem (SEM título nem URL — que vão no preview card).

    Estrutura final no Telegram:
      [CARD DE LINK PREVIEW]
        └─ "Dicas Essenciais"  (site name do og)
        └─ Título do post      (og:title, puxado automaticamente)
        └─ og:description      (puxado automaticamente)
        └─ Imagem grande       (og:image)

      Descrição curta (nosso texto, complementa o do og:description)

      #hashtags

      [BOTÃO "VER RECEITA COMPLETA →"]

    A URL é passada separadamente via link_preview_options.url em
    postar_receita, então NÃO precisa aparecer no texto. Título também é
    exibido pelo card, então evitamos duplicar.
    """
    partes: list[str] = []
    if r.descricao:
        desc = r.descricao.strip()
        if desc:
            desc = desc[0].upper() + desc[1:]
        partes.append(_escape(desc))
        partes.append("")
    partes.append("#LauraSchmidt #Receitas #DicasEssenciais")
    texto = "\n".join(partes)
    # Telegram sendMessage aceita até 4096 chars. Deixa folga.
    if len(texto) > 3800:
        descricao_recortada = (
            r.descricao[: max(0, 3800 - len(texto) + len(r.descricao) - 10)]
            .rsplit(" ", 1)[0]
            + "…"
        )
        r_cortada = Receita(
            url=r.url, titulo=r.titulo,
            descricao=descricao_recortada, imagem=r.imagem,
        )
        return montar_mensagem_link(r_cortada)
    return texto


def _reply_markup_receita(url_receita: str) -> str:
    """Botão inline 'VER RECEITA COMPLETA' que leva ao post do blog."""
    markup = {
        "inline_keyboard": [
            [{"text": "🟢 VER RECEITA COMPLETA  →", "url": url_receita}]
        ]
    }
    return json.dumps(markup, ensure_ascii=False)


def _escape(texto: str) -> str:
    """Escapa caracteres especiais do Markdown (parse_mode=Markdown — modo simples)."""
    return (texto or "").replace("*", "·").replace("_", " ").replace("`", "'").replace("[", "(").replace("]", ")")


def postar_receita(r: Receita, *, bot_token: str, channel_id: str, sessao: requests.Session | None = None) -> dict:
    """Posta a receita no canal no formato link preview (visa AdSense).

    Fluxo (desde 02/12/2026 — pré-sendPhoto):
    1. Envia sendMessage com texto curto + URL no fim do bloco visual.
    2. Telegram gera automaticamente um link preview card (img + título +
       descrição) a partir das meta tags OG do post no blog.
    3. Clicar no card leva DIRETO pro blog → pageview + AdSense.
    4. Também mostra botão inline "VER RECEITA COMPLETA →" no final, dupla
       oportunidade de redirecionamento.

    link_preview_options.prefer_large_media garante preview de imagem grande
    (Bot API 7.0+, Dezembro/2023) — se a OG do post tiver imagem de alta
    resolução, o card fica tão visual quanto o antigo sendPhoto, mas com
    a VANTAGEM do clique levar pro blog.

    Retorna o JSON do Telegram.
    """
    s = sessao or _sessao()
    texto = montar_mensagem_link(r)
    url = TG_API.format(token=bot_token, method="sendMessage")
    link_preview = {
        "url": r.url,
        "prefer_large_media": True,
        "show_above_text": True,
    }
    payload = {
        "chat_id": channel_id,
        "text": texto,
        "parse_mode": "Markdown",
        "disable_notification": False,
        "link_preview_options": json.dumps(link_preview, ensure_ascii=False),
        "reply_markup": _reply_markup_receita(r.url),
    }
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram rejeitou o post: {data}")
    return data


def enviar_mensagem(texto: str, *, bot_token: str, channel_id: str, sessao: requests.Session | None = None) -> dict:
    """Envia uma mensagem de texto simples (sem foto) ao canal."""
    s = sessao or _sessao()
    url = TG_API.format(token=bot_token, method="sendMessage")
    payload = {
        "chat_id": channel_id,
        "text": texto,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram rejeitou a mensagem: {data}")
    return data


def validar_bot(bot_token: str, sessao: requests.Session | None = None) -> dict:
    """Confirma que o token funciona e retorna infos do bot."""
    s = sessao or _sessao()
    resp = s.get(TG_API.format(token=bot_token, method="getMe"), timeout=HTTP_TIMEOUT)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Token inválido: {data}")
    return data["result"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Posta uma receita no canal Telegram.")
    ap.add_argument("--latest", action="store_true", help="posta a receita mais recente")
    ap.add_argument("--slug", help="posta uma receita específica pelo slug")
    ap.add_argument("--dry-run", action="store_true", help="só mostra o caption, não posta")
    args = ap.parse_args(argv)

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()

    if not bot_token or not channel_id:
        print("ERRO: defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHANNEL_ID no ambiente.", file=sys.stderr)
        return 2

    print(f"Validando bot...")
    bot = validar_bot(bot_token)
    print(f"  OK — @{bot['username']} ({bot['first_name']})")

    print("Lendo sitemap...")
    receitas = get_receitas()
    if not receitas:
        print("ERRO: nenhuma receita encontrada no sitemap.", file=sys.stderr)
        return 3

    if args.slug:
        alvo = next((r for r in receitas if r.slug == args.slug), None)
        if not alvo:
            print(f"ERRO: nenhuma receita com slug '{args.slug}'.", file=sys.stderr)
            return 4
    else:
        alvo = receitas[0]

    print(f"Enriquecendo metadados de {alvo.slug}...")
    from sitemap_reader import _enrich
    alvo = _enrich(alvo)
    print(f"  Título: {alvo.titulo}")
    print(f"  Imagem: {alvo.imagem}")

    caption = montar_caption(alvo)
    print(f"\n--- caption ({len(caption)} chars) ---")
    print(caption)
    print(f"--- fim do caption ---\n")

    if args.dry_run:
        print("--dry-run ativo, não postado.")
        return 0

    print(f"Postando no canal {channel_id}...")
    result = postar_receita(alvo, bot_token=bot_token, channel_id=channel_id)
    msg_id = result["result"]["message_id"]
    print(f"  OK — mensagem publicada: message_id={msg_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
