"""Agendador diário.

Decide se agora é horário de postar algo (bom-dia ou receita) e, se for,
qual conteúdo postar.

Estratégia de ramp-up:
- Dia 1: 1 receita
- Dia 2: 2 receitas
- ...
- Dia 12: 12 receitas
- Dia 13+: fica em 12 (regime permanente)
- Além disso, 1 mensagem de bom-dia todo dia às 07:00.

Fuso: Boa Vista (UTC-4, sem horário de verão). Tudo no código usa UTC
internamente e converte apenas para apresentar/comparar.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Literal

BOA_VISTA = timezone(timedelta(hours=-4))
RAMPUP_DIAS = 12
MAX_RECEITAS_DIA = 12
JANELA_ANTES = timedelta(minutes=15)
JANELA_DEPOIS = timedelta(minutes=45)  # tolera atraso do cron GitHub Actions

# Hora da mensagem de bom-dia (Boa Vista)
HORA_BOM_DIA = time(7, 0)

# Janela de postagem de receitas (Boa Vista)
RECEITAS_INICIO = time(7, 30)
RECEITAS_FIM = time(22, 0)

HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_posts.json"
CONFIG_PATH = Path(__file__).parent.parent / "data" / "config.json"


@dataclass
class DecisaoAgendamento:
    tipo: Literal["bom_dia", "receita", "nada"]
    agora_local: datetime
    horario_alvo: time | None = None
    posicao_no_dia: int | None = None  # 1, 2, 3... pra receitas
    total_hoje: int | None = None
    motivo: str = ""


def _carregar_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _carregar_historico() -> list[dict]:
    if not HISTORICO_PATH.exists():
        return []
    return json.loads(HISTORICO_PATH.read_text(encoding="utf-8"))


def _salvar_historico(historico: list[dict]) -> None:
    HISTORICO_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORICO_PATH.write_text(
        json.dumps(historico, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def registrar_post(canal: str, tipo: str, identificador: str, agora: datetime | None = None) -> None:
    """Grava no histórico que um post foi feito. Chame logo depois de postar com sucesso."""
    agora = agora or datetime.now(BOA_VISTA)
    historico = _carregar_historico()
    historico.append(
        {
            "canal": canal,
            "tipo": tipo,  # "bom_dia" ou "receita"
            "id": identificador,  # slug da receita, ou mensagem de bom-dia
            "quando": agora.astimezone(BOA_VISTA).isoformat(),
        }
    )
    _salvar_historico(historico)


def _dia_do_rampup(hoje: date, config: dict) -> int:
    """Calcula em que dia do ramp-up estamos (1-based). Antes do início, retorna 0."""
    inicio_str = config.get("rampup_inicio")
    if not inicio_str:
        return 1  # sem config, assume dia 1 (safe default)
    inicio = date.fromisoformat(inicio_str)
    delta = (hoje - inicio).days + 1
    return max(0, delta)


def receitas_por_dia(hoje: date, config: dict | None = None) -> int:
    """Devolve quantas receitas devem ser postadas hoje (ramp-up progressivo)."""
    cfg = config if config is not None else _carregar_config()
    dia = _dia_do_rampup(hoje, cfg)
    if dia <= 0:
        return 0
    return min(dia, MAX_RECEITAS_DIA)


def horarios_do_dia(n_receitas: int) -> list[time]:
    """Distribui n horários de postagem uniformemente entre RECEITAS_INICIO e RECEITAS_FIM."""
    if n_receitas <= 0:
        return []
    if n_receitas == 1:
        return [RECEITAS_INICIO]
    inicio_min = RECEITAS_INICIO.hour * 60 + RECEITAS_INICIO.minute
    fim_min = RECEITAS_FIM.hour * 60 + RECEITAS_FIM.minute
    passo = (fim_min - inicio_min) / (n_receitas - 1)
    horarios: list[time] = []
    for i in range(n_receitas):
        minutos_total = int(round(inicio_min + i * passo))
        horarios.append(time(minutos_total // 60, minutos_total % 60))
    return horarios


def ja_postou_hoje(tipo: str, canal: str, hoje_local: date, posicao: int | None = None) -> bool:
    """Confere se já postamos uma coisa específica hoje nesse canal."""
    historico = _carregar_historico()
    for h in historico:
        if h.get("canal") != canal or h.get("tipo") != tipo:
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(BOA_VISTA).date()
        except (ValueError, KeyError):
            continue
        if quando != hoje_local:
            continue
        if tipo == "receita" and posicao is not None:
            if h.get("posicao") == posicao:
                return True
        else:
            return True
    return False


def decidir(agora: datetime | None = None, *, canal: str = "telegram") -> DecisaoAgendamento:
    """Núcleo: olha o relógio e decide o que postar (ou não)."""
    agora_utc = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    agora_local = agora_utc.astimezone(BOA_VISTA)
    hoje = agora_local.date()
    config = _carregar_config()

    # 1) Mensagem de bom-dia?
    alvo_bom_dia = datetime.combine(hoje, HORA_BOM_DIA, tzinfo=BOA_VISTA)
    if (alvo_bom_dia - JANELA_ANTES) <= agora_local <= (alvo_bom_dia + JANELA_DEPOIS):
        if not ja_postou_hoje("bom_dia", canal, hoje):
            return DecisaoAgendamento(
                tipo="bom_dia",
                agora_local=agora_local,
                horario_alvo=HORA_BOM_DIA,
                motivo="dentro da janela de bom-dia e ainda não postou hoje",
            )

    # 2) Alguma receita no horário?
    n = receitas_por_dia(hoje, config)
    horarios = horarios_do_dia(n)
    for i, horario in enumerate(horarios, start=1):
        alvo = datetime.combine(hoje, horario, tzinfo=BOA_VISTA)
        if (alvo - JANELA_ANTES) <= agora_local <= (alvo + JANELA_DEPOIS):
            if not ja_postou_hoje("receita", canal, hoje, posicao=i):
                return DecisaoAgendamento(
                    tipo="receita",
                    agora_local=agora_local,
                    horario_alvo=horario,
                    posicao_no_dia=i,
                    total_hoje=n,
                    motivo=f"receita {i}/{n} do dia",
                )

    return DecisaoAgendamento(
        tipo="nada",
        agora_local=agora_local,
        motivo=f"fora de janela (dia tem {n} receitas); horários: " + ", ".join(h.strftime("%H:%M") for h in horarios),
    )


if __name__ == "__main__":
    d = decidir()
    print(f"Agora (Boa Vista): {d.agora_local.strftime('%Y-%m-%d %H:%M')}")
    print(f"Decisão: {d.tipo}")
    print(f"Motivo: {d.motivo}")
    if d.tipo == "receita":
        print(f"Horário alvo: {d.horario_alvo.strftime('%H:%M')} ({d.posicao_no_dia}/{d.total_hoje})")
