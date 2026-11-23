"""Leitor de sitemap do blog Dicas Essenciais.

Baixa sitemap_index.xml, segue pros filhos (post-sitemap.xml) e devolve apenas
as URLs de receita, filtrando posts fora de nicho e rascunhos.

Uso:
    from sitemap_reader import get_receitas
    receitas = get_receitas()
    for r in receitas:
        print(r.url, r.titulo, r.descricao, r.imagem)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable
from xml.etree import ElementTree as ET

import requests
from bs4 import BeautifulSoup

SITEMAP_INDEX_URL = "https://dicasessenciais.net/sitemap_index.xml"
XMLNS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
USER_AGENT = "DicasEssenciaisBot/1.0 (+https://dicasessenciais.net)"
HTTP_TIMEOUT = 20

# Fragmentos de slug que indicam post FORA DO NICHO de receitas.
# Qualquer URL que contenha um destes é descartada.
SLUG_BLOCKLIST = (
    "rascunho-",
    "como-escolher-",
    "como-organizar-",
    "como-deixar-",
    "como-transformar-",
    "como-misturar-",
    "como-otimizar-",
    "guia-completo-para-integrar",
    "home-office",
    "armazenamento-",
    "altura-ideal",
    "iluminacao-e-bem-estar",
    "sala-e-cozinha-integradas",
    "ilha-de-cozinha-em-espaco",
    "divisorias-inteligentes",
    "nichos-discretos",
    "moveis-camuflados",
    "moveis-com-rodizios",
    "parede-multifuncional",
    "camas-com-compartimentos",
    "organizacao-vertical",
    "circulacao-em-espacos",
    "banheiro-com-lavanderia",
    "estantes-suspensas",
    "cores-e-luz-como-criar-separacao",
    "cozinha-pequena-espaco-de-sobra",
    "multifuncionalidade-no-estudio",
    # Off-niche descobertos em produção (plantas/decoração/jardim/feng-shui/casa)
    "plantas-",
    "-plantas-",
    "jardim",
    "decoracao",
    "feng-shui",
    "prosperidade",
    "abundancia",
    "energia-positiva",
    "limpeza-da-casa",
    "varanda",
    "quintal",
    "vasos",
    "flores-",
    "-flores",
    "cortina",
    "tapete",
    "sofa",
    "guarda-roupa",
    "closet",
    "quarto-",
    "banheiro-",
    "cozinha-pequena",
    "espaco-pequeno",
    "iluminacao",
    "pintura",
    "tinta-",
)


@dataclass
class Receita:
    url: str
    titulo: str = ""
    descricao: str = ""
    imagem: str = ""
    lastmod: datetime | None = None

    @property
    def slug(self) -> str:
        return self.url.rstrip("/").rsplit("/", 1)[-1]


def _http_get(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
    resp.raise_for_status()
    return resp.text


def _fetch_child_sitemaps(index_url: str = SITEMAP_INDEX_URL) -> list[str]:
    """Lê o sitemap_index.xml e devolve a lista de sitemaps filhos."""
    root = ET.fromstring(_http_get(index_url))
    return [loc.text.strip() for loc in root.findall(".//sm:sitemap/sm:loc", XMLNS) if loc.text]


def _fetch_urls_from_sitemap(sitemap_url: str) -> list[tuple[str, datetime | None]]:
    """Devolve (url, lastmod) de cada entrada de um sitemap filho."""
    root = ET.fromstring(_http_get(sitemap_url))
    out: list[tuple[str, datetime | None]] = []
    for entry in root.findall(".//sm:url", XMLNS):
        loc = entry.find("sm:loc", XMLNS)
        lastmod = entry.find("sm:lastmod", XMLNS)
        if loc is None or not loc.text:
            continue
        dt: datetime | None = None
        if lastmod is not None and lastmod.text:
            try:
                dt = datetime.fromisoformat(lastmod.text.replace("Z", "+00:00"))
            except ValueError:
                dt = None
        out.append((loc.text.strip(), dt))
    return out


def _is_receita(url: str) -> bool:
    """Filtra URLs: só mantém slugs de receita."""
    slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
    if not slug or slug == "dicasessenciais.net":
        return False
    for bad in SLUG_BLOCKLIST:
        if bad in slug:
            return False
    return True


def _enrich(receita: Receita) -> Receita:
    """Busca título, descrição e imagem do og: tags na página da receita."""
    try:
        html = _http_get(receita.url)
    except requests.RequestException:
        return receita
    soup = BeautifulSoup(html, "lxml")

    def meta(prop: str) -> str:
        tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
        return (tag.get("content") or "").strip() if tag else ""

    receita.titulo = meta("og:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
    receita.descricao = meta("og:description") or meta("description")
    receita.imagem = meta("og:image")
    receita.titulo = re.sub(r"\s*[-–|]\s*Dicas Essenciais\s*$", "", receita.titulo).strip()
    return receita


def get_receitas(enrich: bool = False, limit: int | None = None) -> list[Receita]:
    """Retorna todas as receitas do blog, ordenadas das mais novas pras mais antigas.

    Args:
        enrich: se True, baixa cada página pra extrair título/descrição/imagem via og: tags.
                Lento (1 request por receita). Use False pra só obter URLs.
        limit: quantidade máxima de receitas a retornar.
    """
    receitas: list[Receita] = []
    for sm in _fetch_child_sitemaps():
        if "post-sitemap" not in sm:
            continue
        for url, lastmod in _fetch_urls_from_sitemap(sm):
            if _is_receita(url):
                receitas.append(Receita(url=url, lastmod=lastmod))

    receitas.sort(key=lambda r: r.lastmod or datetime.min, reverse=True)

    if limit is not None:
        receitas = receitas[:limit]

    if enrich:
        receitas = [_enrich(r) for r in receitas]

    return receitas


if __name__ == "__main__":
    import sys

    todas = get_receitas()
    print(f"Total de receitas encontradas: {len(todas)}")
    print("\nAs 10 mais recentes:")
    for r in todas[:10]:
        print(f"  {r.lastmod.date() if r.lastmod else '???'}  {r.slug}")

    if "--enrich" in sys.argv:
        print("\nBuscando metadados da primeira receita como teste...")
        amostra = _enrich(todas[0])
        print(f"  Título:    {amostra.titulo}")
        print(f"  Descrição: {amostra.descricao[:120]}...")
        print(f"  Imagem:    {amostra.imagem}")
