"""Entry-point do cron diário.

Este script é chamado a cada 15 min pelo GitHub Actions. Ele:
1. Olha o relógio e decide se agora é janela de postagem (via scheduler.decidir)
2. Se for bom-dia: pega a mensagem do dia e envia
3. Se for receita: escolhe uma receita que não foi postada recentemente e envia
4. Grava no histórico
5. Atualiza o histórico no git e faz commit (se houve mudança)
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
from datetime import datetime, timedelta

from mensagens_bom_dia import mensagem_do_dia
from scheduler import (
    BOA_VISTA,
    _carregar_historico,
    decidir,
    registrar_post,
)
from sitemap_reader import _enrich, get_receitas
from telegram_poster import enviar_mensagem, postar_receita, validar_bot

CANAL = "telegram"
DIAS_SEM_REPETIR_RECEITA = 30


def _slugs_postadas_recentemente(dias: int = DIAS_SEM_REPETIR_RECEITA) -> set[str]:
    """Pega as slugs de receitas postadas no canal nos últimos N dias."""
    corte = datetime.now(BOA_VISTA) - timedelta(days=dias)
    out: set[str] = set()
    for h in _carregar_historico():
        if h.get("canal") != CANAL or h.get("tipo") != "receita":
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(BOA_VISTA)
        except (ValueError, KeyError):
            continue
        if quando >= corte:
            out.add(h.get("id", ""))
    return out


def escolher_receita():
    """Escolhe uma receita priorizando as nunca postadas, depois as mais antigas."""
    receitas = get_receitas()
    if not receitas:
        raise RuntimeError("Sitemap não retornou receitas")
    recentes = _slugs_postadas_recentemente()
    candidatas = [r for r in receitas if r.slug not in recentes]
    if not candidatas:
        candidatas = receitas
    return random.choice(candidatas)


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_historico(mensagem: str) -> None:
    """Commita data/historico_posts.json se houve mudança, pra não perder entre runs."""
    _run_git("config", "user.email", "actions@github.com")
    _run_git("config", "user.name", "Laura Schmidt Bot")
    code, out = _run_git("status", "--porcelain", "data/historico_posts.json")
    if code != 0 or not out:
        print("sem mudanças no histórico, nada a commitar")
        return
    _run_git("add", "data/historico_posts.json")
    code, out = _run_git("commit", "-m", mensagem)
    if code != 0:
        print(f"falha ao commitar: {out}")
        return
    code, out = _run_git("push")
    if code != 0:
        print(f"falha ao fazer push: {out}")


def main() -> int:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
    if not bot_token or not channel_id:
        print("ERRO: TELEGRAM_BOT_TOKEN e TELEGRAM_CHANNEL_ID são obrigatórios.", file=sys.stderr)
        return 2

    forcar = os.environ.get("FORCAR_POST", "").strip().lower()

    decisao = decidir(canal=CANAL)
    print(f"Agora (Boa Vista): {decisao.agora_local.strftime('%Y-%m-%d %H:%M')}")
    print(f"Decisão: {decisao.tipo} — {decisao.motivo}")

    if forcar in {"bom_dia", "receita"}:
        print(f"⚠️ FORCAR_POST={forcar} — ignorando janela de horário")
        decisao.tipo = forcar  # type: ignore[assignment]

    if decisao.tipo == "nada":
        return 0

    print("Validando bot...")
    bot = validar_bot(bot_token)
    print(f"  OK — @{bot['username']}")

    if decisao.tipo == "bom_dia":
        mensagem = mensagem_do_dia(decisao.agora_local.date())
        print(f"Enviando bom-dia: {mensagem[:60]}...")
        enviar_mensagem(mensagem, bot_token=bot_token, channel_id=channel_id)
        registrar_post(CANAL, "bom_dia", mensagem[:60], decisao.agora_local)
        commit_historico(f"bot: bom-dia {decisao.agora_local.strftime('%Y-%m-%d')}")
        print("✅ bom-dia enviado.")
        return 0

    if decisao.tipo == "receita":
        receita = escolher_receita()
        print(f"Receita escolhida: {receita.slug}")
        receita = _enrich(receita)
        print(f"  Título: {receita.titulo}")
        postar_receita(receita, bot_token=bot_token, channel_id=channel_id)
        import dataclasses
        historico_entry = dataclasses.replace(receita)
        registrar_post(CANAL, "receita", receita.slug, decisao.agora_local)
        # grava também a posição no dia pra evitar duplicata na mesma janela
        hist = _carregar_historico()
        if hist and decisao.posicao_no_dia is not None:
            hist[-1]["posicao"] = decisao.posicao_no_dia
            from scheduler import _salvar_historico
            _salvar_historico(hist)
        if decisao.posicao_no_dia and decisao.total_hoje:
            msg = f"bot: receita {decisao.posicao_no_dia}/{decisao.total_hoje} — {receita.slug}"
        else:
            msg = f"bot: receita forçada — {receita.slug}"
        commit_historico(msg)
        print("✅ receita postada.")
        return 0

    print(f"⚠️ tipo inesperado: {decisao.tipo}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
