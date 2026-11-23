"""Agendador diário multi-canal.

Decide se agora é horário de postar em um canal e, se for, qual conteúdo
postar (bom-dia ou receita).

Cada canal tem sua própria curva de ramp-up definida em data/config.json.
Por exemplo, o Telegram começa em 1 receita/dia e sobe até 12 em 12 dias;
a Fanpage começa em 3 e sobe até 8 em 6 dias.

Fuso: Boa Vista (UTC-4, sem horário de verão). Tudo no código usa UTC
internamente e converte apenas para apresentar/comparar.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Literal

BOA_VISTA = timezone(timedelta(hours=-4))
JANELA_ANTES = timedelta(minutes=15)
JANELA_DEPOIS = timedelta(minutes=45)  # tolera atraso do cron GitHub Actions

HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_posts.json"
CONFIG_PATH = Path(__file__).parent.parent / "data" / "config.json"

# Defaults caso o config.json não exista ou um canal esteja incompleto.
_DEFAULT_CANAL = {
    "ativo": True,
    "rampup_inicio": "2026-11-21",
    "rampup_inicial": 1,
    "rampup_passo_por_dia": 1,
    "max_receitas_dia": 12,
    "hora_bom_dia": "07:00",
    "hora_inicio_receitas": "07:30",
    "hora_fim_receitas": "22:00",
}


@dataclass
class DecisaoAgendamento:
    tipo: Literal["bom_dia", "receita", "nada"]
    agora_local: datetime
    canal: str = ""
    horario_alvo: time | None = None
    posicao_no_dia: int | None = None  # 1, 2, 3... pra receitas
    total_hoje: int | None = None
    motivo: str = ""


def _carregar_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _config_do_canal(canal: str, config: dict | None = None) -> dict:
    """Mescla config do canal com defaults."""
    cfg = config if config is not None else _carregar_config()
    canal_cfg = (cfg.get("canais") or {}).get(canal, {})
    return {**_DEFAULT_CANAL, **canal_cfg}


def _parse_hora(texto: str | None) -> time | None:
    if not texto:
        return None
    h, m = texto.split(":")
    return time(int(h), int(m))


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
    """Grava no histórico que um post foi feito."""
    agora = agora or datetime.now(BOA_VISTA)
    historico = _carregar_historico()
    historico.append(
        {
            "canal": canal,
            "tipo": tipo,
            "id": identificador,
            "quando": agora.astimezone(BOA_VISTA).isoformat(),
        }
    )
    _salvar_historico(historico)


def _dia_do_rampup(hoje: date, canal_cfg: dict) -> int:
    inicio = date.fromisoformat(canal_cfg["rampup_inicio"])
    delta = (hoje - inicio).days + 1
    return max(0, delta)


def receitas_por_dia(hoje: date, canal: str = "telegram", config: dict | None = None) -> int:
    canal_cfg = _config_do_canal(canal, config)
    dia = _dia_do_rampup(hoje, canal_cfg)
    if dia <= 0:
        return 0
    quantidade = canal_cfg["rampup_inicial"] + (dia - 1) * canal_cfg["rampup_passo_por_dia"]
    return min(quantidade, canal_cfg["max_receitas_dia"])


def horarios_do_dia(n_receitas: int, canal: str = "telegram", config: dict | None = None) -> list[time]:
    """Devolve os horários do dia para N posts.

    Dois modos (`modo_distribuicao` no config):
      - "espalhado" (default): distribui N horários uniformemente entre
        hora_inicio e hora_fim. Bom pra Telegram (tocar audiência o dia todo).
      - "concentrado": começa em hora_inicio e soma intervalo fixo de
        `intervalo_minutos` entre cada. Bom pra Fanpage que serve de
        vitrine pros grupos (publicados em D+1 via iXbrowse/Plubee).
    """
    if n_receitas <= 0:
        return []
    canal_cfg = _config_do_canal(canal, config)
    inicio = _parse_hora(canal_cfg["hora_inicio_receitas"])

    modo = canal_cfg.get("modo_distribuicao", "espalhado")
    if modo == "concentrado":
        intervalo = int(canal_cfg.get("intervalo_minutos", 27))
        inicio_min = inicio.hour * 60 + inicio.minute
        horarios: list[time] = []
        for i in range(n_receitas):
            minutos_total = inicio_min + i * intervalo
            minutos_total = min(minutos_total, 23 * 60 + 59)
            horarios.append(time(minutos_total // 60, minutos_total % 60))
        return horarios

    # modo "espalhado": distribui uniformemente entre início e fim
    fim = _parse_hora(canal_cfg["hora_fim_receitas"])
    if n_receitas == 1:
        return [inicio]
    inicio_min = inicio.hour * 60 + inicio.minute
    fim_min = fim.hour * 60 + fim.minute
    passo = (fim_min - inicio_min) / (n_receitas - 1)
    horarios = []
    for i in range(n_receitas):
        minutos_total = int(round(inicio_min + i * passo))
        horarios.append(time(minutos_total // 60, minutos_total % 60))
    return horarios


def ja_postou_hoje(tipo: str, canal: str, hoje_local: date, posicao: int | None = None) -> bool:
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
    """Núcleo: olha o relógio e decide o que postar (ou não) para o canal."""
    agora_utc = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    agora_local = agora_utc.astimezone(BOA_VISTA)
    hoje = agora_local.date()
    config = _carregar_config()
    canal_cfg = _config_do_canal(canal, config)

    if not canal_cfg.get("ativo", True):
        return DecisaoAgendamento(
            tipo="nada", agora_local=agora_local, canal=canal,
            motivo=f"canal {canal} desativado no config",
        )

    # 1) Mensagem de bom-dia?
    hora_bd = _parse_hora(canal_cfg.get("hora_bom_dia"))
    if hora_bd is not None:
        alvo_bom_dia = datetime.combine(hoje, hora_bd, tzinfo=BOA_VISTA)
        if (alvo_bom_dia - JANELA_ANTES) <= agora_local <= (alvo_bom_dia + JANELA_DEPOIS):
            if not ja_postou_hoje("bom_dia", canal, hoje):
                return DecisaoAgendamento(
                    tipo="bom_dia", agora_local=agora_local, canal=canal,
                    horario_alvo=hora_bd,
                    motivo="dentro da janela de bom-dia e ainda não postou hoje",
                )

    # 2) Alguma receita no horário?
    n = receitas_por_dia(hoje, canal, config)
    horarios = horarios_do_dia(n, canal, config)
    for i, horario in enumerate(horarios, start=1):
        alvo = datetime.combine(hoje, horario, tzinfo=BOA_VISTA)
        if (alvo - JANELA_ANTES) <= agora_local <= (alvo + JANELA_DEPOIS):
            if not ja_postou_hoje("receita", canal, hoje, posicao=i):
                return DecisaoAgendamento(
                    tipo="receita", agora_local=agora_local, canal=canal,
                    horario_alvo=horario, posicao_no_dia=i, total_hoje=n,
                    motivo=f"receita {i}/{n} do dia",
                )

    return DecisaoAgendamento(
        tipo="nada", agora_local=agora_local, canal=canal,
        motivo=f"fora de janela (dia tem {n} receitas); horários: "
               + ", ".join(h.strftime("%H:%M") for h in horarios),
    )


if __name__ == "__main__":
    import sys
    canal = sys.argv[1] if len(sys.argv) > 1 else "telegram"
    d = decidir(canal=canal)
    print(f"Canal: {canal}")
    print(f"Agora (Boa Vista): {d.agora_local.strftime('%Y-%m-%d %H:%M')}")
    print(f"Decisão: {d.tipo}")
    print(f"Motivo: {d.motivo}")
    if d.tipo == "receita":
        print(f"Horário alvo: {d.horario_alvo.strftime('%H:%M')} ({d.posicao_no_dia}/{d.total_hoje})")
