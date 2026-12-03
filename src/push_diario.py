"""Envio diário automático de push notification via SendWebPush.

Fluxo:
1. Sorteia uma receita do blog (evita repetir as 30 mais recentes)
2. Monta payload: título + body (og:description) + link + icon (og:image)
3. Dispara POST /api/client/create-push → push vai pros ~213 inscritos
4. Registra no histórico pra evitar repetição

Requer secrets:
  SENDWEBPUSH_TOKEN → token da API SendWebPush
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
from datetime import datetime, time, timedelta

import push_sendwebpush
from scheduler import (
    BOA_VISTA,
    _carregar_historico,
    _salvar_historico,
    registrar_post,
)
from sitemap_reader import _enrich, get_receitas

DOMINIO_ALVO = "dicasessenciais.net"
DIAS_SEM_REPETIR = 30

# Horário alvo pra entrega do push. Como ativamos `local_time=True` na
# API, cada inscrito recebe no fuso dele (BR: 08:00 BV, PT: 08:00 PT, etc).
# Isso dá CTR muito mais alto (comparável aos 19.23% da Receita Leite de
# Pássaro). Se já passou hoje, agenda pra amanhã.
HORA_ALVO = time(8, 0)  # 08:00 no fuso local de cada inscrito


def _slugs_push_recentes(dias: int = DIAS_SEM_REPETIR) -> set[str]:
    """Slugs já enviados via push nos últimos N dias (evita repetir)."""
    corte = datetime.now(BOA_VISTA) - timedelta(days=dias)
    out: set[str] = set()
    for h in _carregar_historico():
        if h.get("canal") != "push_sendwebpush":
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(BOA_VISTA)
        except (ValueError, KeyError):
            continue
        if quando >= corte:
            out.add(h.get("id", ""))
    return out


def escolher_receita_push():
    receitas = get_receitas()
    if not receitas:
        raise RuntimeError("Sitemap retornou nenhuma receita")
    recentes = _slugs_push_recentes()
    candidatas = [r for r in receitas if r.slug not in recentes]
    if not candidatas:
        candidatas = receitas
    return random.choice(candidatas)


def _truncar(texto: str, limite: int) -> str:
    """Trunca preservando palavras inteiras. Adiciona … se cortar."""
    t = (texto or "").strip()
    if len(t) <= limite:
        return t
    cortado = t[: limite - 1].rsplit(" ", 1)[0]
    return cortado + "…"


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def _commit_historico(mensagem: str) -> None:
    _run_git("config", "user.email", "actions@github.com")
    _run_git("config", "user.name", "Laura Schmidt Bot")
    _run_git("add", "data/")
    code, out = _run_git("status", "--porcelain", "data/")
    if code != 0 or not out:
        return
    code, out = _run_git("commit", "-m", mensagem)
    if code == 0:
        _run_git("push")


def main() -> int:
    token = os.environ.get("SENDWEBPUSH_TOKEN", "").strip()
    if not token:
        print("ERRO: defina SENDWEBPUSH_TOKEN", file=sys.stderr)
        return 2

    print("=== 1) Resolver ID do domínio ===")
    try:
        dom_id = push_sendwebpush.encontrar_dominio_id(token, DOMINIO_ALVO)
        print(f"  {DOMINIO_ALVO} → id={dom_id}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ERRO: {exc}", file=sys.stderr)
        return 3

    print("\n=== 2) Escolher receita ===")
    receita = _enrich(escolher_receita_push())
    print(f"  receita: {receita.slug}")
    print(f"  título: {receita.titulo}")
    if not receita.imagem:
        print(f"  ERRO: receita sem og:image (não dá pra enviar push sem ícone)", file=sys.stderr)
        return 4

    # Título do push: ideal < 50 chars pra caber no Chrome/mobile
    titulo = _truncar(receita.titulo.split(":", 1)[0].strip(), 50)
    # Corpo: pega og:description, trunca em 120 chars
    body = _truncar(receita.descricao or "Olha essa receita deliciosa 🍰", 120)

    print(f"  push title ({len(titulo)} chars): {titulo!r}")
    print(f"  push body  ({len(body)} chars): {body!r}")
    print(f"  push icon: {receita.imagem}")
    print(f"  push link: {receita.url}")

    # Calcula horário de agendamento: hoje 08:00 se ainda não passou,
    # senão amanhã 08:00. Com local_time=True, esse horário é no fuso de
    # CADA inscrito (BR recebe 08:00 BV, PT recebe 08:00 PT, etc).
    agora = datetime.now(BOA_VISTA)
    hoje_alvo = agora.replace(hour=HORA_ALVO.hour, minute=HORA_ALVO.minute, second=0, microsecond=0)
    if agora >= hoje_alvo:
        alvo = hoje_alvo + timedelta(days=1)
    else:
        alvo = hoje_alvo
    agendar_str = alvo.strftime("%Y-%m-%d %H:%M")
    print(f"  push agendado para: {agendar_str} (no fuso LOCAL de cada inscrito)")

    print("\n=== 3) Criar push via API ===")
    try:
        r = push_sendwebpush.criar_push(
            token,
            title=titulo,
            body=body,
            link=receita.url,
            icon=receita.imagem,
            domain_ids=[dom_id],
            agendar_para=agendar_str,
            horario_local=True,
        )
        id_push = (r.get("data") or {}).get("id_push")
        print(f"  ✅ {r.get('message')} — id_push={id_push}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ERRO: {exc}", file=sys.stderr)
        return 5

    print("\n=== 4) Registrar no histórico ===")
    agora = datetime.now(BOA_VISTA)
    registrar_post("push_sendwebpush", "receita", receita.slug, agora)
    hist = _carregar_historico()
    if hist:
        hist[-1]["id_push"] = id_push
        hist[-1]["title"] = titulo
        _salvar_historico(hist)

    _commit_historico(f"bot: [push] {receita.slug} enviado (id_push={id_push})")
    print("  ✅ histórico atualizado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
