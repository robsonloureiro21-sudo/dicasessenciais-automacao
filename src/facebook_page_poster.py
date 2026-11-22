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

from fb_pools import (
    CAPTIONS_FIXAS,
    PALAVRAS_CONEXAO,
    TERMOS_INTERACAO,
    URL_BASE_BUSCA,
    URL_LEAD_MAGNET,
    VERBOS_ACAO,
    VERBOS_RESULTADO,
)
from image_utils import preparar_para_fanpage
from sitemap_reader import Receita, _enrich, get_receitas

FB_API = "https://graph.facebook.com/v21.0/{path}"
HTTP_TIMEOUT = 60

# Linha "Ingredient..." com "Ver mais" como TEXTO LITERAL. Isso simula o
# botão nativo do Facebook e gera curiosidade sem precisar de caption longo.
# O usuário vê "Ingredient...Ver mais" achando que o post foi truncado,
# clica na imagem esperando ver mais, e acaba abrindo o post em tela cheia
# — onde vê o primeiro comentário com o link.
LINHA_VER_MAIS = "Ingredient...Ver mais"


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


def _extrair_nome_curto(receita: Receita, max_palavras: int = 5) -> str:
    """Devolve o nome da receita em 3-5 palavras, preservando acentos do
    título real quando possível.

    Estratégia:
    1. Pega o título do post e corta antes do primeiro ":" (os títulos do
       Rank Math são "Nome da Receita: Subtítulo chamativo").
    2. Trunca em max_palavras.
    3. Se não houver título, cai no slug como fallback (sem acento).
    """
    titulo = (receita.titulo or "").strip()
    nome = titulo.split(":", 1)[0].strip() if titulo else ""
    if not nome:
        # fallback via slug
        palavras = receita.slug.replace("_", "-").split("-")
        resultado: list[str] = []
        for i, p in enumerate(palavras[:max_palavras]):
            if i > 0 and p.lower() in PALAVRAS_CONEXAO:
                resultado.append(p.lower())
            else:
                resultado.append(p.capitalize())
        return " ".join(resultado)

    # Trunca o título por palavras, preservando capitalização original.
    palavras = nome.split()
    if len(palavras) <= max_palavras:
        return nome
    cortadas = palavras[:max_palavras]
    # Se a última palavra for conexão (de, com, na...), remove pra não
    # deixar pendurado — melhor cortar antes do que ficar "Kibe de Forno Recheado com".
    while cortadas and cortadas[-1].lower() in PALAVRAS_CONEXAO:
        cortadas.pop()
    return " ".join(cortadas)


def _termo_de_busca(slug: str) -> str:
    """Primeira palavra significativa do slug, pra usar em ?s=termo.
    Ex.: "pudim-de-morango" -> "pudim"; "bolo-de-leite-condensado" -> "bolo".
    """
    partes = slug.replace("_", "-").split("-")
    for p in partes:
        if p and p.lower() not in PALAVRAS_CONEXAO:
            return p.lower()
    return slug.split("-", 1)[0]


def _termo_de_busca_expandido(slug: str, n_palavras: int = 2) -> str:
    """Primeiras N palavras significativas do slug, com "+" separando (padrão
    de query string do WordPress). Ex.: "batata-gratinada" -> "batata+gratinada".
    """
    partes = slug.replace("_", "-").split("-")
    termos: list[str] = []
    for p in partes:
        if not p:
            continue
        if p.lower() in PALAVRAS_CONEXAO and termos:
            # inclui conexão só se já tem pelo menos uma palavra válida
            termos.append(p.lower())
            continue
        if p.lower() in PALAVRAS_CONEXAO:
            continue
        termos.append(p.lower())
        if len([t for t in termos if t not in PALAVRAS_CONEXAO]) >= n_palavras:
            break
    return "+".join(termos) if termos else _termo_de_busca(slug)


def _escolher_caption_curto(receita: Receita, rng: random.Random) -> str:
    """50% chance de usar caption fixa ("Anote essa receita"), 50% usa o
    nome curto extraído do slug ("Kibe de forno")."""
    if rng.random() < 0.5:
        return rng.choice(CAPTIONS_FIXAS)
    return _extrair_nome_curto(receita)


def _gerar_cta_comentario(rng: random.Random) -> str:
    """Combina os 3 componentes do CTA. Ex.: "Diga EU e receba a receita aqui 👇👇👇".
    Combinações: 8 x 7 x 5 = 280 variações teóricas, x2 pelo emoji opcional = 560.
    """
    v1 = rng.choice(VERBOS_ACAO)
    termo = rng.choice(TERMOS_INTERACAO)
    v2 = rng.choice(VERBOS_RESULTADO)
    # 60% com setinha tripla (padrão clássico), 40% sem (versão mais sóbria)
    sufixo = " 👇👇👇" if rng.random() < 0.6 else ""
    return f"{v1} {termo} e {v2} a receita aqui{sufixo}"


def montar_caption(receita: Receita, *, seed: int | None = None) -> str:
    """Caption curto do post — somente 2 linhas.

    Padrão (baseado nos posts reais do Robson):
        <linha 1: chamada curta>
        Ingredient...Ver mais

    "Ver mais" é texto LITERAL (não botão do Facebook). Simula uma
    truncagem fake pra gerar curiosidade — o usuário clica na imagem
    pensando que tem conteúdo escondido e acaba abrindo o post em tela
    cheia, onde vê o primeiro comentário com o link.
    """
    rng = random.Random(seed) if seed is not None else random
    chamada = _escolher_caption_curto(receita, rng)
    return f"{chamada}\n{LINHA_VER_MAIS}"


def _gerar_link(receita: Receita, rng: random.Random) -> str:
    """Escolhe o link a partir do slug.

    Distribuição definida pelo Robson: 60% do tráfego pro blog (gera
    pageview e AdSense) e 40% pra landing /dicas-receitasvip/ (que
    redireciona pro canal Telegram, captura o lead).

    Dentro dos 60% do blog, varia o formato de URL pra não ficar
    previsível ao Meta:
      25% — busca ampla: ?s={primeira palavra}    (ex.: "pudim")
      15% — busca média: ?s={duas palavras}       (ex.: "batata+gratinada")
      20% — URL direta da receita                  (SEO/link juice)

    Fora dos 60% do blog:
      40% — landing /dicas-receitasvip/            (captação pro Telegram)
    """
    r = rng.random()
    if r < 0.25:
        termo = _termo_de_busca(receita.slug)
        return URL_BASE_BUSCA.format(termo=termo)
    if r < 0.40:
        termo = _termo_de_busca_expandido(receita.slug, n_palavras=2)
        return URL_BASE_BUSCA.format(termo=termo)
    if r < 0.60:
        return receita.url
    return URL_LEAD_MAGNET


def montar_comentario(receita: Receita, *, seed: int | None = None) -> str:
    """Primeiro comentário com CTA + link, postado 2-3h depois do post."""
    rng = random.Random(seed) if seed is not None else random
    cta = _gerar_cta_comentario(rng)
    link = _gerar_link(receita, rng)
    return f"{cta}\n{link}"


def postar_imagem(
    receita: Receita,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica a foto da receita na Fanpage em formato 1080x1350 (4:5)
    com fundo blur cinematográfico. Retorna {id, post_id}.
    """
    if not receita.imagem:
        raise ValueError(f"Receita sem og:image: {receita.url}")
    caption = montar_caption(receita)

    # Baixa, redimensiona pra 1080x1350 e faz upload da imagem final.
    # Padrão "cor_dominante" reproduz o estilo que o Robson já usava manualmente.
    imagem = preparar_para_fanpage(receita.imagem, tipo_fundo="cor_dominante")

    s = sessao or _sessao()
    url = FB_API.format(path=f"{page_id}/photos")
    payload = {"caption": caption, "access_token": page_token}
    arquivos = {"source": (imagem.nome, imagem.bytes, imagem.mime)}
    resp = s.post(url, data=payload, files=arquivos, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou o post: {data['error']}")

    # Logo depois de postar, a página curte o próprio post pra dar o
    # empurrão inicial ao algoritmo. Falha aqui não deve derrubar o post —
    # já postou, se não conseguir curtir é só uma perda marginal.
    post_id_para_like = data.get("post_id") or data.get("id")
    if post_id_para_like:
        try:
            curtir_post(str(post_id_para_like), page_token=page_token, sessao=s)
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: falha ao curtir o post {post_id_para_like}: {exc}")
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


def curtir_post(
    post_id: str,
    *,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Curte um post na Fanpage. A própria Page vira o 1º like.

    Esse "seed like" dá um empurrão inicial ao algoritmo do Facebook —
    o post sai da linha de base de 0 interações, o que historicamente
    aumenta o alcance orgânico inicial.
    """
    s = sessao or _sessao()
    url = FB_API.format(path=f"{post_id}/likes")
    resp = s.post(url, data={"access_token": page_token}, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou o like: {data['error']}")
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
