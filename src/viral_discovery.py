"""Garimpa receitas em alta em várias plataformas externas.

Hoje implementado:
- Google Trends (sem API key — pytrends via scraping do site público)

Pendente (próximas versões):
- YouTube Shorts (precisa YOUTUBE_API_KEY)
- TikTok (scraper open-source)
- Pinterest (precisa aprovação de app)
"""
from __future__ import annotations

import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# Seeds pra buscar rising queries relacionadas em comida/receita no Brasil.
# cat=71 é "Food & Drink" no taxonomia do Google Trends.
GT_SEEDS = ("receita", "bolo", "sobremesa", "almoço", "jantar", "lanche")
GT_CATEGORIA_COMIDA = 71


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


def garimpar_todas_fontes() -> list[ReceitaViral]:
    """Roda todas as fontes disponíveis e agrega resultados.

    Placeholder pros próximos sources. Hoje só Google Trends.
    """
    print("  → Google Trends")
    virais = garimpar_google_trends()
    print(f"    {len(virais)} resultados")
    # TODO: YouTube Shorts, TikTok, Pinterest
    return virais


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
