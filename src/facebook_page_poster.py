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
    from drive_images import (
        ImagemViral,
        _score_match,
        baixar_imagem as _drive_baixar,
        escolher_imagem as _drive_escolher,
        listar_imagens as _drive_listar,
        slug_bate,
        slug_from_filename,
    )
    _DRIVE_DISPONIVEL = True
except ImportError:
    _DRIVE_DISPONIVEL = False
    ImagemViral = None  # type: ignore[misc,assignment]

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
    """Comentário com CTA + link direto (legado — usado só em testes manuais).

    O fluxo em produção usa `montar_comentario_pair` que retorna duas
    versões: uma SEM link (publicada logo após o post) e outra COM link
    (edição 5-6h depois).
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


def montar_comentario_pair(
    receita: Receita,
    *,
    seed: int | None = None,
    posicao_no_dia: int | None = None,
    total_hoje: int | None = None,
    data_iso: str | None = None,
) -> tuple[str, str]:
    """Gera o par (texto_sem_link, texto_com_link) com o MESMO CTA.

    - Fase 1 (publicar logo após o post): CTA puro, sem URL. Mantém o
      post sendo visto pelo Facebook como "só imagem + engajamento" e
      preserva o alcance orgânico inicial.
    - Fase 2 (editar 5-6h depois): mesmo CTA + link. O comentário já é
      top-of-page da própria Fanpage; edição injeta o link quando o
      alcance base já foi computado.
    """
    rng = random.Random(seed) if seed is not None else random
    cta = _gerar_cta_comentario(rng)
    link = _gerar_link(
        receita, rng,
        posicao_no_dia=posicao_no_dia,
        total_hoje=total_hoje,
        data_iso=data_iso,
    )
    return cta, f"{cta}\n{link}"


def _drive_habilitado() -> bool:
    return (
        _DRIVE_DISPONIVEL
        and bool(os.environ.get("GOOGLE_DRIVE_CREDENTIALS_JSON", "").strip())
    )


def escolher_par_imagem_receita(
    receitas: list[Receita],
    *,
    slugs_recentes: set[str] | None = None,
    seed: int | None = None,
):
    """Sorteia uma imagem do Drive e procura a receita correspondente no sitemap.

    Garante que imagem postada + caption + link do comentário apontam
    para o MESMO prato. Evita o cenário de postar "Selinho de Marido"
    com link pra "Pavê Napolitano".

    Retorna (ImagemViral, Receita) ou None se o Drive não estiver
    disponível ou nenhuma imagem tiver receita correspondente.
    """
    if not _drive_habilitado():
        return None

    try:
        imagens = _drive_listar()
    except Exception as exc:  # noqa: BLE001
        print(f"  aviso: falha ao listar Drive ({exc})")
        return None
    if not imagens:
        return None

    recentes = slugs_recentes or set()
    # Remove recentes (nome sem extensão); se sobrar vazio, ignora o filtro
    candidatas = [i for i in imagens if i.nome.rsplit(".", 1)[0] not in recentes]
    if not candidatas:
        candidatas = imagens

    rng = random.Random(seed) if seed is not None else random
    # Embaralha pra variar qual imagem é testada primeiro
    ordem = list(candidatas)
    rng.shuffle(ordem)

    # Mapa de slug da receita para a receita
    receitas_por_slug = {r.slug: r for r in receitas}

    sem_match: list[str] = []
    for img in ordem:
        slug_img = slug_from_filename(img.nome)
        if not slug_img:
            continue
        # 1) Igualdade exata ganha
        if slug_img in receitas_por_slug:
            return img, receitas_por_slug[slug_img]
        # 2) Melhor match por palavras-chave (menor diferença)
        melhores: list[tuple[int, Receita]] = []
        for slug_r, receita in receitas_por_slug.items():
            score = _score_match(slug_img, slug_r)
            if score >= 0:
                melhores.append((score, receita))
        if melhores:
            melhores.sort(key=lambda t: -t[0])
            return img, melhores[0][1]
        sem_match.append(img.nome)

    if sem_match:
        print(f"  aviso: {len(sem_match)} imagens do Drive sem receita correspondente")
        print(f"    (primeiras: {', '.join(sem_match[:3])})")
    return None


def _obter_imagem_para_post(receita: Receita) -> tuple[bytes, str, str]:
    """Baixa a imagem do Drive por slug da receita OU gera pelo og:image.

    Preferência: busca no Drive uma imagem cujo nome case com o slug
    da receita (ex: slug 'selinho-de-marido' procura
    'Selinho de Marido.*'). Se não achar, cai pro og:image do blog.

    Essa função é usada quando a receita já foi escolhida antes
    (modo compatível com o fluxo antigo); o fluxo novo usa
    `escolher_par_imagem_receita` e passa a imagem diretamente.
    """
    if _drive_habilitado():
        try:
            imagens = _drive_listar()
            for img in imagens:
                if slug_bate(slug_from_filename(img.nome), receita.slug):
                    bytes_img = _drive_baixar(img.file_id)
                    print(f"  imagem (Drive, slug match): {img.nome}")
                    return bytes_img, img.mime, img.nome
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: falha no Drive ({exc}) — usando og:image")

    if not receita.imagem:
        raise ValueError(f"Receita sem og:image e Drive sem match: {receita.url}")
    imagem = preparar_para_fanpage(receita.imagem, tipo_fundo="cor_dominante")
    print(f"  imagem (og:image resized): {receita.slug}")
    return imagem.bytes, imagem.mime, imagem.nome


def _postar_bytes(
    bytes_img: bytes,
    nome_img: str,
    mime_img: str,
    caption: str,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None,
) -> dict:
    """Upload bruto de uma imagem já em bytes."""
    s = sessao or _sessao()
    url = FB_API.format(path=f"{page_id}/photos")
    payload = {"caption": caption, "access_token": page_token}
    arquivos = {"source": (nome_img, bytes_img, mime_img)}
    resp = s.post(url, data=payload, files=arquivos, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou o post: {data['error']}")

    post_id_para_like = data.get("post_id") or data.get("id")
    if post_id_para_like:
        try:
            curtir_post(str(post_id_para_like), page_token=page_token, sessao=s)
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: falha ao curtir o post {post_id_para_like}: {exc}")
    return data


def postar_imagem(
    receita: Receita,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica a foto na Fanpage. Procura no Drive uma imagem cujo nome
    case com o slug da receita; se não achar, cai no og:image resized.
    """
    caption = montar_caption(receita)
    bytes_img, mime_img, nome_img = _obter_imagem_para_post(receita)
    return _postar_bytes(
        bytes_img, nome_img, mime_img, caption,
        page_id=page_id, page_token=page_token, sessao=sessao,
    )


def postar_par(
    receita: Receita,
    img_meta,
    *,
    page_id: str,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Publica um par (imagem do Drive, receita correspondente) já resolvido.

    Usado pelo fluxo que sorteia imagem primeiro e busca receita correspondente,
    garantindo que a imagem na foto, o caption e o link no comentário apontam
    para o mesmo prato.
    """
    caption = montar_caption(receita)
    bytes_img = _drive_baixar(img_meta.file_id)
    print(f"  imagem (par Drive): {img_meta.nome} → receita {receita.slug}")
    return _postar_bytes(
        bytes_img, img_meta.nome, img_meta.mime, caption,
        page_id=page_id, page_token=page_token, sessao=sessao,
    )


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


def editar_comentario(
    comment_id: str,
    novo_texto: str,
    *,
    page_token: str,
    sessao: requests.Session | None = None,
) -> dict:
    """Edita o texto de um comentário existente via POST /{comment-id}.

    Usado pela estratégia de 2 fases: primeiro comentário sem link,
    algumas horas depois edita injetando o link externo. Isso mantém o
    alcance orgânico alto (post nasce "limpo" sem link) enquanto o CTA
    inicial já reserva a posição de top comment da própria página.
    """
    s = sessao or _sessao()
    url = FB_API.format(path=comment_id)
    payload = {"message": novo_texto, "access_token": page_token}
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Facebook rejeitou a edição do comentário: {data['error']}")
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


def obter_permalink(
    post_id: str,
    *,
    page_token: str,
    sessao: requests.Session | None = None,
    verbose: bool = False,
) -> str | None:
    """Retorna a URL canônica (com pfbid) do post via Graph API.

    Essa URL é mais apresentável que o shortcut facebook.com/{post_id}:
    traz o username da Fanpage visível (ex: /inspiresaborvida/posts/pfbid...)
    o que é importante na hora de distribuir nos grupos via Plubee —
    link com username real tem mais cara de "humano" e menos de "bot".

    Tenta 2 formatos:
    1. ID combinado (page_id_post_id) — formato padrão do histórico
    2. Só o post_id interno (parte depois do "_") — alguns tokens só
       aceitam esse
    """
    s = sessao or _sessao()

    def _tentar(pid: str) -> tuple[str | None, str | None]:
        url = FB_API.format(path=pid)
        resp = s.get(
            url,
            params={"access_token": page_token, "fields": "permalink_url"},
            timeout=HTTP_TIMEOUT,
        )
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            return None, f"resposta não-JSON HTTP {resp.status_code}"
        if "error" in data:
            err = data["error"]
            return None, f"{err.get('code')}/{err.get('type', '?')}: {err.get('message', '')[:120]}"
        return data.get("permalink_url"), None

    # 1) Formato combinado
    permalink, erro = _tentar(post_id)
    if permalink:
        return permalink
    if verbose and erro:
        print(f"    [obter_permalink] {post_id} erro combinado: {erro}")

    # 2) Só a parte depois do "_"
    if "_" in post_id:
        pid_curto = post_id.rsplit("_", 1)[1]
        permalink, erro = _tentar(pid_curto)
        if permalink:
            return permalink
        if verbose and erro:
            print(f"    [obter_permalink] {pid_curto} erro curto: {erro}")
    return None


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
