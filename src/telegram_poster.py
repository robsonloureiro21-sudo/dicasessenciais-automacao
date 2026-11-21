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
    """Posta a receita no canal como foto + caption. Retorna o JSON do Telegram."""
    if not r.imagem:
        raise ValueError(f"Receita sem imagem (og:image): {r.url}")

    s = sessao or _sessao()
    caption = montar_caption(r)
    url = TG_API.format(token=bot_token, method="sendPhoto")
    payload = {
        "chat_id": channel_id,
        "photo": r.imagem,
        "caption": caption,
        "parse_mode": "Markdown",
        "disable_notification": False,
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
