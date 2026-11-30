"""Analytics da Fanpage via Graph API.

Puxa engajamento visível dos posts (reactions, comments, shares) e computa
métricas agregadas. NÃO puxa impressões/alcance porque o Facebook
descontinuou essas métricas na API pública em algum momento de 2024/2025.

As métricas que sobraram são suficientes pra avaliar:
- Quais posts engajam mais do que outros
- Se o shadow ban tá "cedendo" (algum post rompendo a média)
- Comparar temas (receitas doces vs salgadas, etc)

Requer FACEBOOK_PAGE_ACCESS_TOKEN com scope pages_read_engagement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

FB_API = "https://graph.facebook.com/v21.0/{path}"
HTTP_TIMEOUT = 30


@dataclass
class PostMetrics:
    post_id: str
    message: str
    created_time: str
    reactions: int
    comments: int
    shares: int

    @property
    def engajamento(self) -> int:
        return self.reactions + self.comments + self.shares

    @property
    def created_dt(self) -> datetime:
        return datetime.fromisoformat(self.created_time.replace("Z", "+00:00"))

    @property
    def titulo_curto(self) -> str:
        """Primeira linha da mensagem, truncada."""
        msg = (self.message or "").split("\n", 1)[0].strip()
        if not msg:
            return "(sem texto)"
        return msg[:60] + ("…" if len(msg) > 60 else "")


def _sessao() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=3, backoff_factor=2,
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET"]),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def listar_posts_recentes(
    page_id: str, page_token: str, *, dias: int = 30, limite: int = 100,
) -> list[PostMetrics]:
    """Lista posts dos últimos N dias com métricas de engajamento."""
    s = _sessao()
    since = int((datetime.now(timezone.utc) - timedelta(days=dias)).timestamp())
    posts: list[PostMetrics] = []
    url: str | None = FB_API.format(path=f"{page_id}/posts")
    params: dict[str, Any] | None = {
        "fields": "id,message,created_time,reactions.summary(total_count),comments.summary(total_count),shares",
        "since": since,
        "limit": 50,
        "access_token": page_token,
    }
    while url and len(posts) < limite:
        resp = s.get(url, params=params, timeout=HTTP_TIMEOUT)
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"Erro ao listar posts: {data['error']}")
        for p in data.get("data", []):
            r = (p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
            c = (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
            sh = (p.get("shares") or {}).get("count", 0)
            posts.append(
                PostMetrics(
                    post_id=p["id"],
                    message=p.get("message", "") or "",
                    created_time=p["created_time"],
                    reactions=r,
                    comments=c,
                    shares=sh,
                )
            )
        # A URL `next` já vem com todos os parâmetros embutidos; nas
        # próximas iterações passa só a URL sem params adicionais.
        url = (data.get("paging") or {}).get("next")
        params = None
    return posts[:limite]


@dataclass
class Sumario:
    total_posts: int = 0
    total_reacoes: int = 0
    total_comentarios: int = 0
    total_shares: int = 0
    engajamento_total: int = 0
    engajamento_medio: float = 0.0
    melhor_post: PostMetrics | None = None
    pior_post: PostMetrics | None = None
    posts: list[PostMetrics] = field(default_factory=list)


def sumarizar(posts: list[PostMetrics]) -> Sumario:
    """Gera estatísticas agregadas da lista de posts."""
    if not posts:
        return Sumario()
    s = Sumario(
        total_posts=len(posts),
        total_reacoes=sum(p.reactions for p in posts),
        total_comentarios=sum(p.comments for p in posts),
        total_shares=sum(p.shares for p in posts),
        posts=posts,
    )
    s.engajamento_total = s.total_reacoes + s.total_comentarios + s.total_shares
    s.engajamento_medio = s.engajamento_total / s.total_posts
    # Ordena por engajamento; desconta "1 like + 1 comentário de seed" da própria page
    # pra achar o "melhor real"
    por_engajamento = sorted(posts, key=lambda p: p.engajamento, reverse=True)
    s.melhor_post = por_engajamento[0]
    s.pior_post = por_engajamento[-1]
    return s


def filtrar_recentes(posts: list[PostMetrics], horas: int) -> list[PostMetrics]:
    """Retorna só posts publicados nas últimas N horas."""
    corte = datetime.now(timezone.utc) - timedelta(hours=horas)
    return [p for p in posts if p.created_dt >= corte]
