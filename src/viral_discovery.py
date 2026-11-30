"""Garimpa receitas em alta em várias plataformas externas.

Hoje implementado:
- Google Trends (sem API key — pytrends via scraping do site público)
- YouTube Data API v3 (precisa YOUTUBE_API_KEY)

Pendente (próximas versões):
- TikTok (scraper open-source)
- Pinterest (precisa aprovação de app)
"""
from __future__ import annotations

import os
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

# Seeds pra buscar rising queries relacionadas em comida/receita no Brasil.
# cat=71 é "Food & Drink" no taxonomia do Google Trends.
GT_SEEDS = ("receita", "bolo", "sobremesa", "almoço", "jantar", "lanche")
GT_CATEGORIA_COMIDA = 71

# Queries de busca no YouTube pra pegar o que viralizou recentemente no BR.
YT_QUERIES = (
    "receita",
    "receita fácil",
    "bolo",
    "sobremesa",
    "receita rápida",
    "almoço fácil",
)
YT_API_BASE = "https://www.googleapis.com/youtube/v3"


@dataclass
class ReceitaViral:
    titulo: str
    plataforma: str
    metrica: str  # texto formatado (ex: "↑185%", "2.3M views")
    link: str | None
    descricao: str
    no_blog: str | None = None  # slug do blog que bate, se houver

    @property
    def status_blog(self) -> str:
        if self.no_blog:
            return f"✅ No blog: /{self.no_blog}/"
        return "❌ NÃO TEM — pode publicar!"


def _norm(txt: str) -> str:
    """Remove acentos e lowercase."""
    s = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode("ascii")
    return s.lower().strip()


def garimpar_google_trends() -> list[ReceitaViral]:
    """Rising queries de comida no Brasil (últimos 7 dias).

    Pytrends usa scraping do Google Trends — raramente rate-limitado se
    rodar 1x/dia. Falha silenciosamente por seed (continua pros próximos).
    """
    try:
        from pytrends.request import TrendReq
    except ImportError:
        print("  pytrends não instalado, pulando Google Trends")
        return []

    try:
        trends = TrendReq(hl="pt-BR", tz=180, timeout=(10, 25))
    except Exception as exc:  # noqa: BLE001
        print(f"  erro iniciando pytrends: {exc}")
        return []

    virais: list[ReceitaViral] = []
    vistos: set[str] = set()
    for seed in GT_SEEDS:
        try:
            trends.build_payload(
                [seed], cat=GT_CATEGORIA_COMIDA, geo="BR", timeframe="now 7-d",
            )
            related = trends.related_queries()
            rising_df = (related.get(seed) or {}).get("rising")
            if rising_df is None or rising_df.empty:
                continue
            for _, row in rising_df.head(5).iterrows():
                query = str(row["query"]).strip()
                if not query or _norm(query) in vistos:
                    continue
                vistos.add(_norm(query))
                value = row["value"]
                if isinstance(value, (int, float)):
                    metrica = f"↑{int(value)}%"
                else:
                    metrica = str(value)
                virais.append(
                    ReceitaViral(
                        titulo=query.title(),
                        plataforma="Google Trends",
                        metrica=metrica,
                        link=f"https://www.google.com/search?q={query.replace(' ', '+')}",
                        descricao=f"Rising query (seed: {seed})",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            print(f"  erro no seed '{seed}': {exc}")
            continue
        # Pequena pausa entre seeds pra evitar rate-limit
        time.sleep(1.5)
    return virais


def _fmt_views(n: int) -> str:
    """Formata número de views em M/K pra ficar legível."""
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def garimpar_youtube_shorts(api_key: str) -> list[ReceitaViral]:
    """Busca vídeos de receita viralizando no YouTube BR (últimos 7 dias).

    Estratégia:
    1. Pra cada query seed, pede o `search` ordenado por `viewCount` (mais
       vistos no período). Filtra por videoDuration=short (shorts) + regionCode=BR.
    2. Agrega IDs únicos e busca estatísticas detalhadas em UM só call.
    3. Rankeia por views e retorna top N.

    Custo: cada search = 100 unidades, cada videos.list = 1 unidade.
    Com 6 queries, gasta ~604 unidades/dia do quota de 10.000.
    """
    if not api_key:
        return []

    s = requests.Session()
    publishedAfter = (
        datetime.now(timezone.utc) - timedelta(days=7)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    video_ids: set[str] = set()
    for q in YT_QUERIES:
        try:
            r = s.get(
                f"{YT_API_BASE}/search",
                params={
                    "part": "snippet",
                    "q": q,
                    "type": "video",
                    "videoDuration": "short",  # shorts (<60s)
                    "regionCode": "BR",
                    "relevanceLanguage": "pt",
                    "publishedAfter": publishedAfter,
                    "order": "viewCount",
                    "maxResults": 10,
                    "key": api_key,
                },
                timeout=30,
            )
            data = r.json()
            if "error" in data:
                print(f"  erro em query '{q}': {data['error'].get('message', '')[:100]}")
                continue
            for item in data.get("items", []):
                vid = (item.get("id") or {}).get("videoId")
                if vid:
                    video_ids.add(vid)
        except Exception as exc:  # noqa: BLE001
            print(f"  exceção em query '{q}': {exc}")
            continue

    if not video_ids:
        return []

    # Pega estatísticas de todos de uma vez (até 50 IDs por call)
    detalhes: list[dict] = []
    ids_list = list(video_ids)
    for i in range(0, len(ids_list), 50):
        lote = ids_list[i : i + 50]
        try:
            r = s.get(
                f"{YT_API_BASE}/videos",
                params={
                    "part": "snippet,statistics",
                    "id": ",".join(lote),
                    "key": api_key,
                },
                timeout=30,
            )
            data = r.json()
            if "error" in data:
                continue
            detalhes.extend(data.get("items", []))
        except Exception as exc:  # noqa: BLE001
            print(f"  exceção buscando detalhes: {exc}")
            continue

    virais: list[ReceitaViral] = []
    for item in detalhes:
        snip = item.get("snippet", {})
        stats = item.get("statistics", {})
        views = int(stats.get("viewCount", 0))
        likes = int(stats.get("likeCount", 0))
        titulo = snip.get("title", "")[:100].strip()
        if not titulo or views < 1000:
            continue
        # Limpa hashtags e emojis repetitivos do título
        titulo_limpo = titulo.split("#", 1)[0].strip().rstrip("!,.?")
        virais.append(
            ReceitaViral(
                titulo=titulo_limpo,
                plataforma="YouTube Shorts",
                metrica=f"{_fmt_views(views)} views",
                link=f"https://youtube.com/shorts/{item['id']}",
                descricao=f"👁 {views:,} • 👍 {likes:,} • canal: {snip.get('channelTitle', '?')}",
            )
        )

    # Ordena por views (decrescente)
    virais.sort(
        key=lambda v: int(v.metrica.replace("M views", "000000").replace("K views", "000").replace(" views", "").replace(".", "")),
        reverse=True,
    )
    return virais


def garimpar_todas_fontes() -> list[ReceitaViral]:
    """Roda todas as fontes disponíveis e agrega resultados ordenados.

    Ordem no relatório: YouTube > Google Trends (próximas: Pinterest > TikTok).
    """
    todas: list[ReceitaViral] = []

    yt_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if yt_key:
        print("  → YouTube Shorts")
        yt = garimpar_youtube_shorts(yt_key)
        print(f"    {len(yt)} resultados")
        todas.extend(yt)
    else:
        print("  → YouTube Shorts: YOUTUBE_API_KEY ausente, pulado")

    print("  → Google Trends")
    gt = garimpar_google_trends()
    print(f"    {len(gt)} resultados")
    todas.extend(gt)

    return todas


def cross_check_blog(
    virais: list[ReceitaViral], slugs_blog: set[str],
) -> None:
    """Pra cada viral, confere se existe receita similar no blog (mutates in place).

    Match: duas ou mais palavras significativas do título do viral batem
    com o slug. Palavras-stop (de, da, com, etc) não contam.
    """
    STOP = {"de", "da", "do", "das", "dos", "com", "e", "a", "o", "em", "no", "na", "por"}
    for v in virais:
        palavras_v = {w for w in _norm(v.titulo).split() if w and w not in STOP}
        if not palavras_v:
            continue
        melhor_match: str | None = None
        melhor_score = 0
        for slug in slugs_blog:
            palavras_s = {w for w in _norm(slug).replace("-", " ").split() if w and w not in STOP}
            inter = palavras_v & palavras_s
            score = len(inter)
            # Match se tem >= 2 palavras em comum E o score é maior que o anterior
            if score >= 2 and score > melhor_score:
                melhor_score = score
                melhor_match = slug
        v.no_blog = melhor_match
