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

import hashlib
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

try:
    from drive_images import baixar_imagem as _drive_baixar, escolher_imagem as _drive_escolher
    _DRIVE_DISPONIVEL = True
except ImportError:
    _DRIVE_DISPONIVEL = False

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


def _slot_do_dia(
    posicao_no_dia: int, total_hoje: int, data_iso: str, proporcao_landing: float = 0.4,
) -> str:
    """Decide se o post desta posição vai pra 'blog' ou 'landing'.

    Garante distribuição DETERMINÍSTICA 60/40 no dia (em vez de só
    estatística por sorteio), com a ordem embaralhada por data pra não
    ficar "primeiro post sempre é landing" etc.

    Exemplo: dia com 8 posts → 3 landing, 5 blog (ordem varia).
    Exemplo: dia com 5 posts → 2 landing, 3 blog.
    """
    qtd_landing = round(total_hoje * proporcao_landing)
    qtd_blog = max(0, total_hoje - qtd_landing)
    slots = ["blog"] * qtd_blog + ["landing"] * qtd_landing
    # Seed baseada na data pra ordem variar por dia mas ser estável dentro dele
    seed = int(hashlib.md5(data_iso.encode()).hexdigest()[:8], 16)
    rng_slot = random.Random(seed)
    rng_slot.shuffle(slots)
    idx = max(0, min(len(slots) - 1, posicao_no_dia - 1))
    return slots[idx] if slots else "landing"


def _gerar_link(
    receita: Receita,
    rng: random.Random,
    *,
    posicao_no_dia: int | None = None,
    total_hoje: int | None = None,
    data_iso: str | None = None,
) -> str:
    """Escolhe o link a partir do slug.

    Distribuição pedida pelo Robson: 60% dos posts do DIA levam tráfego
    pro blog (pageview + AdSense), 40% pra landing /dicas-receitasvip/
    (captura pro canal Telegram). Determinístico pela data+posição.

    Quando posicao_no_dia/total_hoje NÃO são passados (teste manual,
    força post, etc.), cai no modo probabilístico 60/40.

    Dentro dos links de blog, varia o formato:
      ≈42% — busca ampla ?s={1 palavra}
      ≈25% — busca média ?s={2 palavras}
      ≈33% — URL direta da receita
    """
    if posicao_no_dia and total_hoje and data_iso:
        slot = _slot_do_dia(posicao_no_dia, total_hoje, data_iso)
    else:
        slot = "landing" if rng.random() < 0.4 else "blog"

    if slot == "landing":
        return URL_LEAD_MAGNET

    # Dentro do blog, sorteia o formato
    r = rng.random()
    if r < 0.42:
        return URL_BASE_BUSCA.format(termo=_termo_de_busca(receita.slug))
    if r < 0.67:
        return URL_BASE_BUSCA.format(
            termo=_termo_de_busca_expandido(receita.slug, n_palavras=2)
        )
    return receita.url


def montar_comentario(
    receita: Receita,
    *,
    seed: int | None = None,
    posicao_no_dia: int | None = None,
    total_hoje: int | None = None,
    data_iso: str | None = None,
) -> str:
    """Primeiro comentário com CTA + link, postado 2-3h depois do post.

    Se posicao_no_dia + total_hoje + data_iso forem passados, a escolha
    do link segue a distribuição determinística 60/40 do dia. Caso
    contrário, cai no modo probabilístico (útil pra teste manual).
    """
    rng = random.Random(seed) if seed is not None else random
    cta = _gerar_cta_comentario(rng)
    link = _gerar_link(
        receita, rng,
        posicao_no_dia=posicao_no_dia,
        total_hoje=total_hoje,
        data_iso=data_iso,
    )
    return f"{cta}\n{link}"


def _obter_imagem_para_post(receita: Receita) -> tuple[bytes, str, str]:
    """Decide de onde vem a imagem do post FB Page.

    Prioridade:
    1. Banco de virais no Drive (1080x1350 já pronto) — se disponível
    2. og:image do blog + resize cor_dominante (fallback)

    Retorna (bytes, mime, nome_arquivo).
    """
    if _DRIVE_DISPONIVEL and os.environ.get("GOOGLE_DRIVE_CREDENTIALS_JSON", "").strip():
        try:
            img_meta = _drive_escolher()
            bytes_img = _drive_baixar(img_meta.file_id)
            print(f"  imagem (Drive): {img_meta.nome}")
            return bytes_img, img_meta.mime, img_meta.nome
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: falha ao buscar imagem do Drive ({exc}) — usando og:image")

    # Fallback: og:image do blog com resize cor_dominante.
    if not receita.imagem:
        raise ValueError(f"Receita sem og:image e Drive indisponível: {receita.url}")
    imagem = preparar_para_fanpage(receita.imagem, tipo_fundo="cor_dominante")
    print(f"  imagem (og:image resized): {receita.slug}")
    return imagem.bytes, imagem.mime, imagem.nome


def postar_imagem(
    receita: Receita,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica a foto na Fanpage. Usa banco de virais do Drive se disponível,
    senão cai no og:image com resize 1080x1350. Retorna {id, post_id}.
    """
    caption = montar_caption(receita)
    bytes_img, mime_img, nome_img = _obter_imagem_para_post(receita)

    s = sessao or _sessao()
    url = FB_API.format(path=f"{page_id}/photos")
    payload = {"caption": caption, "access_token": page_token}
    arquivos = {"source": (nome_img, bytes_img, mime_img)}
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
