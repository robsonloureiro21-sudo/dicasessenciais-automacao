"""Postador na Fanpage (Inspire Sabor & Vida) via Graph API.

Estratégia (herdada da operação pré-automação):
1. Posta foto com caption CURTO que termina em "Ingrediente..." para explorar
   o botão "Ver mais" nativo do Facebook e manter a imagem como destaque.
2. Agenda um primeiro comentário com o link da receita para 2-3h depois,
   evitando a penalização de alcance que o Facebook aplica em posts com link
   publicados cedo demais.

Variáveis de ambiente:
    FACEBOOK_PAGE_ACCESS_TOKEN  — token permanente da página
    FACEBOOK_PAGE_ID            — id numérico da Fanpage
"""
from __future__ import annotations

import os
import random
import sys

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from fb_pools import CAPTIONS_CURTOS, CTAS_COMENTARIO
from sitemap_reader import Receita, _enrich, get_receitas

FB_API = "https://graph.facebook.com/v21.0/{path}"
HTTP_TIMEOUT = 60

# Caracteres mínimos no caption pra o Facebook mostrar o botão "Ver mais".
# Acima disso, a legenda aparece truncada com o botão, que é o efeito que
# queremos.
CAPTION_MIN_CHARS = 280


def _sessao() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=2,
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter)
    return s


def montar_caption(receita: Receita, *, seed: int | None = None) -> str:
    """Caption curto com "Ingredientes:" seguido da descrição.

    O caption completo é longo o bastante para o Facebook truncar e mostrar
    o botão "Ver mais" — só a primeira linha ("Anote essa receita") e o
    começo da segunda ("Ingredient...") ficam visíveis no feed.
    """
    rng = random.Random(seed) if seed is not None else random
    chamada = rng.choice(CAPTIONS_CURTOS)
    descricao = (receita.descricao or receita.titulo).strip()
    if descricao:
        descricao = descricao[0].upper() + descricao[1:]

    partes = [chamada, "", "Ingredientes:", descricao]
    caption = "\n".join(partes)

    # Garante o truncamento: se por acaso a descricao for muito curta,
    # completa com um teaser padrao.
    if len(caption) < CAPTION_MIN_CHARS:
        padding = (
            "\n\nReceita completa, com modo de preparo e dicas, no link"
            " abaixo nos comentários — você vai amar essa!"
        )
        caption = caption + padding
    return caption


def montar_comentario(receita: Receita, *, seed: int | None = None) -> str:
    """Primeiro comentário com CTA + link (postado 2-3h depois do post)."""
    rng = random.Random(seed) if seed is not None else random
    cta = rng.choice(CTAS_COMENTARIO)
    link = _gerar_link(receita, rng)
    return f"{cta}\n{link}"


def _gerar_link(receita: Receita, rng: random.Random) -> str:
    """Varia entre URL direta e URL de busca no blog, anti-spam."""
    # 80% das vezes manda link direto (melhor pra SEO/AdSense)
    # 20% manda link de busca (?s=termo) — variação anti-padrão
    if rng.random() < 0.8:
        return receita.url
    termo = receita.slug.split("-", 1)[0]
    return f"https://dicasessenciais.net/?s={termo}"


def postar_imagem(
    receita: Receita,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica a foto da receita na Fanpage. Retorna {id, post_id}."""
    if not receita.imagem:
        raise ValueError(f"Receita sem og:image: {receita.url}")
    caption = montar_caption(receita)
    s = sessao or _sessao()
    url = FB_API.format(path=f"{page_id}/photos")
    payload = {
        "url": receita.imagem,
        "caption": caption,
        "access_token": page_token,
    }
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou o post: {data['error']}")
    return data


def postar_comentario(
    post_id: str,
    texto: str,
    *,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica um comentário em um post existente."""
    s = sessao or _sessao()
    url = FB_API.format(path=f"{post_id}/comments")
    payload = {"message": texto, "access_token": page_token}
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou o comentário: {data['error']}")
    return data


def validar_token(page_token: str) -> dict:
    """Confere que o token funciona e retorna infos da página."""
    s = _sessao()
    resp = s.get(
        FB_API.format(path="me?fields=id,name"),
        params={"access_token": page_token},
        timeout=HTTP_TIMEOUT,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Token inválido: {data['error']}")
    return data


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Testa postagem na Fanpage.")
    ap.add_argument("--slug", help="slug específica (default: mais recente)")
    ap.add_argument("--dry-run", action="store_true", help="só mostra o caption")
    args = ap.parse_args()

    token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()

    if not args.dry_run and (not token or not page_id):
        print("ERRO: defina FACEBOOK_PAGE_ACCESS_TOKEN e FACEBOOK_PAGE_ID.", file=sys.stderr)
        return 2

    if not args.dry_run:
        print("Validando token...")
        info = validar_token(token)
        print(f"  OK — {info.get('name')} (id={info.get('id')})")

    print("Lendo receitas...")
    receitas = get_receitas()
    alvo = next((r for r in receitas if r.slug == args.slug), None) if args.slug else receitas[0]
    if not alvo:
        print(f"Receita '{args.slug}' não encontrada", file=sys.stderr)
        return 3

    alvo = _enrich(alvo)
    print(f"  {alvo.slug} — {alvo.titulo}")

    caption = montar_caption(alvo)
    comentario = montar_comentario(alvo)
    print(f"\n--- CAPTION ({len(caption)} chars) ---\n{caption}\n--- fim ---\n")
    print(f"--- COMENTÁRIO (para 2-3h depois) ---\n{comentario}\n--- fim ---\n")

    if args.dry_run:
        print("--dry-run ativo, nada foi postado.")
        return 0

    print("Postando foto...")
    resultado = postar_imagem(alvo, page_id=page_id, page_token=token)
    print(f"  OK — post_id={resultado.get('post_id')} photo_id={resultado.get('id')}")
    print("\nObs.: o comentário com link NÃO foi postado agora — vai ser agendado")
    print("pelo módulo de fila (comentarios_pendentes.json) pra 2-3h depois.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
