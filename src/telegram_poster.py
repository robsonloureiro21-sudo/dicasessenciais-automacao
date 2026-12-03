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
import random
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


# Palavras do slug que são "ligação" (de, da, com, etc) e não servem
# pra identificar a categoria da receita. Mesmo conjunto usado pelo
# facebook_page_poster — mantém sincronia com o pool de CTAs.
_PALAVRAS_CONEXAO = frozenset({
    "de", "da", "do", "das", "dos",
    "com", "sem", "na", "no", "nas", "nos",
    "ao", "a", "o", "e",
    "para", "pra",
    "em", "ou",
})


def _categoria_da_receita(slug: str) -> str:
    """Extrai a primeira palavra significativa do slug como categoria.

    Ex: "bolo-de-cenoura" → "bolo"
        "pudim-de-leite-condensado" → "pudim"
        "lasanha-de-berinjela" → "lasanha"
    """
    partes = (slug or "").replace("_", "-").split("-")
    for p in partes:
        if p and p.lower() not in _PALAVRAS_CONEXAO:
            return p.lower()
    return (slug or "receitas").split("-", 1)[0]


# Variações do CTA "clique na imagem" — rotaciona pra não ficar repetitivo
# nos 12 posts/dia. Público feminino, tom carinhoso com emojis.
_CTA_IMAGEM = (
    "💕 Clique na imagem acima pra ver a receita completa 👆",
    "👆 Toque na imagem acima pra abrir a receita completinha ✨",
    "💖 Cliquinha na imagem aí em cima pra ver a receita completa 🥰",
    "✨ Toca na imagem acima e abre a receita completinha 💕",
    "🥰 Clica na imagem aí em cima pra ver tudo direitinho 👆",
    "💝 Aperta na imagem aí em cima e vê a receita completinha ✨",
)

# Variações do BÔNUS — chamada pra pesquisa por categoria no blog.
# O `{cat}` vira a categoria (bolo, pudim, etc) e `{url}` é o link.
_BONUS_MSG = (
    "✨ *BÔNUS*: [Veja mais receitas de {cat} que estão bombando no blog]({url}) 👇",
    "🌸 *DICA EXTRA*: [Olha quantas receitas de {cat} pra você escolher]({url}) 💕",
    "🍰 *BÔNUS*: [Mais receitas de {cat} pra você se apaixonar]({url}) 😍",
    "💖 *EXTRA*: [Vem ver essas receitas de {cat} pra se inspirar]({url}) 🌸",
    "✨ *VEJA TAMBÉM*: [Receitas de {cat} que estão fazendo sucesso aqui]({url}) 💕",
    "🥰 *BÔNUS*: [Receitas de {cat} pra você babar]({url}) 😋",
)

# Categorias populares pra sortear no BÔNUS. A ideia é EXPOR o lead a
# categorias diferentes da do post atual — descobre receitas novas,
# gera mais pageview no blog (AdSense). Mantém só termos que realmente
# retornam resultados consistentes na pesquisa (?s=X) do WordPress.
# Sempre em minúsculas e sem acento (mesma convenção dos links ?s=).
_CATEGORIAS_BONUS = (
    "bolo", "torta", "pudim", "lasanha", "sobremesa",
    "pao", "biscoito", "pave", "mousse", "salgado",
    "doce", "massa", "carne", "frango", "sopa",
    "salada", "almoco", "jantar", "pizza", "sorvete",
    "brigadeiro", "cupcake", "coxinha", "risoto", "strogonoff",
    "panqueca", "quiche", "escondidinho", "nhoque", "empadao",
)


def _categoria_bonus_aleatoria(categoria_do_post: str, rng: random.Random) -> str:
    """Sorteia uma categoria popular DIFERENTE da do post atual.

    Expõe o lead a conteúdo que ele não buscou — descoberta + mais
    pageview no blog. Se por algum motivo não houver opções (lista curta
    demais), retorna "bolo" como fallback universalmente popular.
    """
    atual = (categoria_do_post or "").lower()
    opcoes = [c for c in _CATEGORIAS_BONUS if c != atual]
    return rng.choice(opcoes) if opcoes else "bolo"


def montar_mensagem_link(r: Receita) -> str:
    """Monta o corpo da mensagem (só CTA + BÔNUS + hashtags).

    Estrutura final no Telegram:
      [CARD DE LINK PREVIEW com og:image, og:title, og:description]

      💕 Clique na imagem acima pra ver a receita completa 👆

      ✨ BÔNUS: [link pra pesquisa da categoria]

      #hashtags

      [BOTÃO "VER RECEITA COMPLETA →"]

    A URL do post é passada via link_preview_options.url em postar_receita,
    então não precisa aparecer no texto. O título e a descrição do post
    aparecem no próprio card de preview — a gente NÃO duplica aqui embaixo
    (desde 03/12/2026, pedido do Robson, pra não poluir visual).

    O link do BÔNUS é markdown [texto](URL), clicável mas sem gerar outro
    preview (o preview continua sendo apenas o do post principal).
    """
    rng = random.Random()
    partes: list[str] = []

    # CTA — clique na imagem pra receita completa (sorteia variação)
    partes.append(rng.choice(_CTA_IMAGEM))
    partes.append("")

    # BÔNUS — link pra pesquisa de uma CATEGORIA DIFERENTE da do post
    # atual. Faz o lead descobrir conteúdo novo e aumenta pageviews
    # porque ele vai pra uma lista de várias opções em vez do mesmo tema.
    cat_do_post = _categoria_da_receita(r.slug)
    cat_bonus = _categoria_bonus_aleatoria(cat_do_post, rng)
    url_pesquisa = f"https://dicasessenciais.net/?s={cat_bonus}"
    partes.append(
        rng.choice(_BONUS_MSG).format(cat=cat_bonus, url=url_pesquisa)
    )
    partes.append("")

    partes.append("#LauraSchmidt #Receitas #DicasEssenciais")
    return "\n".join(partes)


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
