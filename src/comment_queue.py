"""Fila de comentários atrasados.

Um post na Fanpage não publica o link imediatamente — isso derruba o alcance.
A gente agenda o primeiro comentário com link pra 2-3h depois (aleatório),
e esse módulo processa a fila a cada 15 min.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from pathlib import Path

import requests

from facebook_page_poster import postar_comentario
from scheduler import BOA_VISTA

QUEUE_PATH = Path(__file__).parent.parent / "data" / "comentarios_pendentes.json"
HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_comentarios.json"

DELAY_MIN_MINUTOS = 2 * 60      # 2h
DELAY_MAX_MINUTOS = 3 * 60      # 3h
HORA_INICIO_SEGURA = time(7, 0)
HORA_FIM_SEGURA = time(23, 0)


@dataclass
class ComentarioPendente:
    post_id: str
    page_id: str
    texto: str
    agendado_para: str  # ISO datetime Boa Vista
    receita_slug: str
    criado_em: str


def _carregar(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _salvar(path: Path, dados) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def _agora_local() -> datetime:
    return datetime.now(BOA_VISTA)


def _ajusta_para_janela_humana(dt: datetime) -> datetime:
    """Se o horário cair fora da janela 07h-23h, empurra pra manhã seguinte."""
    hora = dt.time()
    if hora < HORA_INICIO_SEGURA:
        # madrugada — adia pra 07:00-07:45 do mesmo dia
        return dt.replace(hour=7, minute=random.randint(0, 45), second=random.randint(0, 59))
    if hora > HORA_FIM_SEGURA:
        # noite alta — adia pra 07:00-08:00 do dia seguinte
        amanha = dt + timedelta(days=1)
        return amanha.replace(hour=7, minute=random.randint(0, 59), second=random.randint(0, 59))
    return dt


def agendar(
    *,
    post_id: str,
    page_id: str,
    texto: str,
    receita_slug: str,
    agora: datetime | None = None,
) -> datetime:
    """Adiciona um comentário à fila para publicação futura."""
    agora = agora or _agora_local()
    atraso = timedelta(minutes=random.randint(DELAY_MIN_MINUTOS, DELAY_MAX_MINUTOS))
    alvo = _ajusta_para_janela_humana(agora + atraso)

    fila: list[dict] = _carregar(QUEUE_PATH, [])
    fila.append(
        asdict(
            ComentarioPendente(
                post_id=post_id,
                page_id=page_id,
                texto=texto,
                agendado_para=alvo.isoformat(),
                receita_slug=receita_slug,
                criado_em=agora.isoformat(),
            )
        )
    )
    _salvar(QUEUE_PATH, fila)
    return alvo


def processar_pendentes(*, page_token: str, agora: datetime | None = None) -> list[dict]:
    """Posta todos os comentários cuja hora já passou. Retorna lista de ações."""
    agora = agora or _agora_local()
    fila: list[dict] = _carregar(QUEUE_PATH, [])
    if not fila:
        return []

    remanescentes: list[dict] = []
    publicados: list[dict] = []
    historico: list[dict] = _carregar(HISTORICO_PATH, [])

    for item in fila:
        try:
            alvo = datetime.fromisoformat(item["agendado_para"]).astimezone(BOA_VISTA)
        except (KeyError, ValueError):
            remanescentes.append(item)
            continue

        if alvo > agora:
            remanescentes.append(item)
            continue

        try:
            resultado = postar_comentario(
                item["post_id"], item["texto"], page_token=page_token
            )
            historico.append(
                {
                    **item,
                    "publicado_em": agora.isoformat(),
                    "comment_id": resultado.get("id"),
                }
            )
            publicados.append(item)
        except Exception as exc:  # noqa: BLE001
            # erro transitório: mantém na fila com tentativas
            item["tentativas"] = item.get("tentativas", 0) + 1
            item["ultimo_erro"] = str(exc)
            if item["tentativas"] >= 5:
                # desiste após 5 tentativas; vai pro histórico como "falha"
                historico.append(
                    {**item, "publicado_em": None, "status": "falhou"}
                )
            else:
                remanescentes.append(item)

    _salvar(QUEUE_PATH, remanescentes)
    _salvar(HISTORICO_PATH, historico)
    return publicados


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_fila(mensagem: str) -> None:
    """Commita data/comentarios_pendentes.json e data/historico_comentarios.json."""
    _run_git("config", "user.email", "actions@github.com")
    _run_git("config", "user.name", "Laura Schmidt Bot")
    _run_git("add", "data/comentarios_pendentes.json", "data/historico_comentarios.json")
    code, out = _run_git("status", "--porcelain")
    if code != 0 or not out:
        return
    code, out = _run_git("commit", "-m", mensagem)
    if code == 0:
        _run_git("push")


def main() -> int:
    page_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    if not page_token:
        print("ERRO: FACEBOOK_PAGE_ACCESS_TOKEN ausente.", file=sys.stderr)
        return 2

    agora = _agora_local()
    fila = _carregar(QUEUE_PATH, [])
    pendentes = sum(
        1 for i in fila
        if datetime.fromisoformat(i.get("agendado_para", "1970-01-01T00:00+00:00"))
        .astimezone(BOA_VISTA) <= agora
    )
    print(f"Agora (BV): {agora.strftime('%Y-%m-%d %H:%M')}")
    print(f"Fila: {len(fila)} itens, {pendentes} prontos pra postar")

    publicados = processar_pendentes(page_token=page_token, agora=agora)
    print(f"Publicados neste run: {len(publicados)}")
    for p in publicados:
        print(f"  - {p['receita_slug']}: {p['texto'][:60]}...")

    if publicados:
        commit_fila(f"bot: {len(publicados)} comentários publicados na Fanpage")
    return 0


if __name__ == "__main__":
    sys.exit(main())
