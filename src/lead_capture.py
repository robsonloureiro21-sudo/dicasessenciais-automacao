"""Pipelines de captação de lead via Messenger.

Substitui o que o Robson rodava no ManyChat (pago).

Pipeline A — Comment Reply
  - A cada 10 min pega comentários NOVOS nos posts da Fanpage (últimas 24h).
  - Pra cada comentário ainda não processado, envia DM privada via
    Private Reply API com Button Template.
  - O botão leva pro /dicas-receitasvip/.
  - Métricas reais do Robson: 95.4% CTR na DM, 7% dos leads clicaram no
    botão.

Pipeline B — DM Auto-Reply
  - A cada 10 min pega mensagens novas na caixa da Fanpage.
  - Filtra as que contêm uma das keywords (oi, cade, receita, ...).
  - Envia a mesma Button Template de resposta.

Cooldown: um mesmo usuário não recebe DM mais de uma vez em 30 dias,
pra evitar parecer spammer.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from lead_pools import (
    BOTAO_TEXTOS,
    COMMENT_PUBLIC_DIRECIONAMENTO_DM,
    COMMENT_PUBLIC_REPLIES,  # legado, não usado desde 30/11/2026
    COMMENT_REPLY_MENSAGENS,  # legado, não usado desde 30/11/2026
    DM_REPLY_MENSAGENS,
    FALLBACK_NOME,
    KEYWORDS_DM,
    URL_LANDING,
)

# Pools acima marcados como legado continuam importados pra não quebrar
# ferramentas externas que leiam esse módulo — removem num cleanup futuro.
_ = (COMMENT_PUBLIC_REPLIES, COMMENT_REPLY_MENSAGENS)

FB_API = "https://graph.facebook.com/v21.0/{path}"
HTTP_TIMEOUT = 30
COOLDOWN_DIAS = 30
JANELA_COMENTARIOS_HORAS = 24

HISTORICO_PATH = Path(__file__).parent.parent / "data" / "leads_atendidos.json"


@dataclass
class Lead:
    tipo: str              # "comment" ou "dm"
    user_id: str           # PSID do Messenger
    nome: str              # Primeiro nome, ou "amiga"
    origem_id: str         # comment_id (comment) ou message_id (dm)
    mensagem_enviada: str
    quando: str            # ISO datetime UTC


def _sessao() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=2,
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def _carregar_historico() -> list[dict]:
    if not HISTORICO_PATH.exists():
        return []
    try:
        return json.loads(HISTORICO_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _salvar_historico(historico: list[dict]) -> None:
    HISTORICO_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORICO_PATH.write_text(
        json.dumps(historico, ensure_ascii=False, indent=2), encoding="utf-8",
    )


def _usuario_em_cooldown(historico: list[dict], user_id: str) -> bool:
    agora = datetime.now(timezone.utc)
    corte = agora - timedelta(days=COOLDOWN_DIAS)
    for h in historico:
        if h.get("user_id") != user_id:
            continue
        try:
            quando = datetime.fromisoformat(h["quando"]).astimezone(timezone.utc)
        except (ValueError, KeyError):
            continue
        if quando >= corte:
            return True
    return False


def _origem_ja_processada(historico: list[dict], origem_id: str) -> bool:
    return any(h.get("origem_id") == origem_id for h in historico)


def _button_template(texto: str, *, url: str = URL_LANDING, titulo_botao: str | None = None) -> dict:
    """Monta o payload do Button Template (igual o ManyChat fazia)."""
    titulo = titulo_botao or random.choice(BOTAO_TEXTOS)
    return {
        "attachment": {
            "type": "template",
            "payload": {
                "template_type": "button",
                "text": texto,
                "buttons": [
                    {"type": "web_url", "url": url, "title": titulo},
                ],
            },
        }
    }


def _buscar_nome(user_id: str, *, page_token: str, s: requests.Session) -> str:
    """Pega o primeiro nome do usuário via Graph API. Cai no fallback se der erro."""
    try:
        resp = s.get(
            FB_API.format(path=user_id),
            params={"fields": "first_name", "access_token": page_token},
            timeout=HTTP_TIMEOUT,
        )
        data = resp.json()
        nome = (data.get("first_name") or "").strip()
        return nome if nome else FALLBACK_NOME
    except Exception:  # noqa: BLE001
        return FALLBACK_NOME


def _enviar_private_reply_a_comentario(
    comment_id: str, mensagem_text: str, *, page_token: str, s: requests.Session,
) -> dict:
    """POST /{comment-id}/private_replies com Button Template."""
    url = FB_API.format(path=f"{comment_id}/private_replies")
    message = _button_template(mensagem_text)
    payload = {"message": json.dumps(message, ensure_ascii=False), "access_token": page_token}
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"private_replies falhou: {data['error']}")
    return data


def _responder_publicamente_no_comentario(
    comment_id: str, texto: str, *, page_token: str, s: requests.Session,
) -> dict:
    """POST /{comment-id}/comments — reply público no comentário original.

    Serve 3 propósitos: a pessoa vê que foi avisada ("confere o privado"),
    social proof pra quem lê a thread, e sinal de engajamento pro algoritmo.
    """
    url = FB_API.format(path=f"{comment_id}/comments")
    resp = s.post(
        url, data={"message": texto, "access_token": page_token}, timeout=HTTP_TIMEOUT,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"reply publico falhou: {data['error']}")
    return data


def _curtir_comentario(
    comment_id: str, *, page_token: str, s: requests.Session,
) -> dict:
    """POST /{comment-id}/likes — a Page curte o comentário."""
    url = FB_API.format(path=f"{comment_id}/likes")
    resp = s.post(url, data={"access_token": page_token}, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"like em comentario falhou: {data['error']}")
    return data


def _enviar_dm_direta(
    psid: str, mensagem_text: str, *, page_token: str, s: requests.Session,
) -> dict:
    """POST /me/messages pra DM direta (resposta a uma DM que chegou)."""
    url = FB_API.format(path="me/messages")
    payload = {
        "recipient": json.dumps({"id": psid}),
        "message": json.dumps(_button_template(mensagem_text), ensure_ascii=False),
        "messaging_type": "RESPONSE",
        "access_token": page_token,
    }
    resp = s.post(url, data=payload, timeout=HTTP_TIMEOUT)
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"messages falhou: {data['error']}")
    return data


# =============================================================================
# Pipeline A — Comment Reply
# =============================================================================


def _listar_comentarios_recentes(page_id: str, *, page_token: str, s: requests.Session) -> list[dict]:
    """Lista comentários dos posts da Fanpage nas últimas 24h."""
    since = int((datetime.now(timezone.utc) - timedelta(hours=JANELA_COMENTARIOS_HORAS)).timestamp())
    resp = s.get(
        FB_API.format(path=f"{page_id}/feed"),
        params={
            "fields": "id,created_time,comments.limit(50){id,from,message,created_time}",
            "since": since,
            "limit": 25,
            "access_token": page_token,
        },
        timeout=HTTP_TIMEOUT,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"feed falhou: {data['error']}")
    posts = data.get("data", [])
    print(f"  posts no feed (últimas {JANELA_COMENTARIOS_HORAS}h): {len(posts)}")
    out: list[dict] = []
    for post in posts:
        comentarios = ((post.get("comments") or {}).get("data")) or []
        print(f"    post {post['id']}: {len(comentarios)} comentários")
        for c in comentarios:
            autor = c.get("from") or {}
            autor_nome = autor.get("name", "")
            autor_id = autor.get("id", "")
            msg_curta = (c.get("message", "") or "")[:40]
            # Pula comentários da própria Page (com from preenchido == page_id)
            if autor_id and autor_id == page_id:
                print(f"      SKIP (é a Page): {autor_nome} — {msg_curta!r}")
                continue
            # Comentários de usuários reais em apps em modo "Desenvolvimento"
            # vêm sem `from` (política do FB pós-Cambridge Analytica).
            # Private Reply API aceita só o comment_id, então processamos
            # mesmo sem autor — usamos comment_id como chave de cooldown.
            if not autor_id:
                print(f"      OK (anônimo): — {msg_curta!r}")
            else:
                print(f"      OK: {autor_nome} ({autor_id[:10]}...) — {msg_curta!r}")
            out.append(
                {
                    "comment_id": c["id"],
                    "post_id": post["id"],
                    "user_id": autor_id,  # pode ser "" quando o FB não revela
                    "message": c.get("message", ""),
                    "created_time": c.get("created_time"),
                }
            )
    return out


def processar_comentarios(page_id: str, page_token: str) -> list[Lead]:
    """Pipeline A: comentários novos → reply PÚBLICO direcionando pra DM.

    Estratégia (desde 30/11/2026): o Facebook endureceu Private Reply API
    (retorna erro 100/33 mesmo com app Live e todas as permissões). Em vez
    de mandar DM direto, o bot responde publicamente no comentário pedindo
    pra pessoa mandar OI no privado. Aí o Pipeline B (DM Auto-Reply) pega
    a DM voluntária e responde com Button Template.

    Vantagem: converte mais (quem foi pro Messenger é mais quente que
    quem só recebeu DM passiva) e dá social proof pra thread do comentário.
    """
    s = _sessao()
    historico = _carregar_historico()
    leads: list[Lead] = []
    for c in _listar_comentarios_recentes(page_id, page_token=page_token, s=s):
        if _origem_ja_processada(historico, c["comment_id"]):
            continue
        # Cooldown por user_id só se o FB revelou o autor. Quando `from`
        # vem vazio (novo padrão do FB), desduplica por comment_id via
        # _origem_ja_processada acima.
        if c["user_id"] and _usuario_em_cooldown(historico, c["user_id"]):
            continue
        if c["user_id"]:
            nome = _buscar_nome(c["user_id"], page_token=page_token, s=s)
        else:
            nome = FALLBACK_NOME

        # Ação principal: comentar publicamente direcionando pra DM.
        texto = random.choice(COMMENT_PUBLIC_DIRECIONAMENTO_DM).format(nome=nome)
        try:
            _responder_publicamente_no_comentario(
                c["comment_id"], texto, page_token=page_token, s=s,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  erro em comment {c['comment_id']}: {exc}")
            continue

        # Pós: curtir o comentário. Falha aqui NÃO desfaz o lead.
        try:
            _curtir_comentario(c["comment_id"], page_token=page_token, s=s)
        except Exception as exc:  # noqa: BLE001
            print(f"  aviso: like em comentario falhou em {c['comment_id']}: {exc}")

        lead = Lead(
            tipo="comment",
            user_id=c["user_id"],
            nome=nome,
            origem_id=c["comment_id"],
            mensagem_enviada=texto,
            quando=datetime.now(timezone.utc).isoformat(),
        )
        historico.append(asdict(lead))
        leads.append(lead)
    if leads:
        _salvar_historico(historico)
    return leads


# =============================================================================
# Pipeline B — DM Auto-Reply
# =============================================================================


def _match_keyword(texto: str) -> bool:
    """Confere se o texto da DM contém alguma das keywords."""
    if not texto:
        return False
    normalizada = texto.lower().strip()
    return any(k.lower() in normalizada for k in KEYWORDS_DM)


def _listar_conversas_recentes(page_id: str, *, page_token: str, s: requests.Session) -> list[dict]:
    """Lista mensagens recentes das conversas (DMs) da Fanpage."""
    resp = s.get(
        FB_API.format(path=f"{page_id}/conversations"),
        params={
            "fields": "participants,updated_time,messages.limit(5){id,from,message,created_time}",
            "limit": 25,
            "access_token": page_token,
        },
        timeout=HTTP_TIMEOUT,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"conversations falhou: {data['error']}")
    out: list[dict] = []
    corte = datetime.now(timezone.utc) - timedelta(hours=JANELA_COMENTARIOS_HORAS)
    for conv in data.get("data", []):
        messages = ((conv.get("messages") or {}).get("data")) or []
        for m in messages:
            autor = m.get("from") or {}
            if not autor.get("id") or autor.get("id") == page_id:
                continue
            try:
                quando = datetime.fromisoformat(
                    m["created_time"].replace("Z", "+00:00")
                )
            except (ValueError, KeyError):
                continue
            if quando < corte:
                continue
            out.append(
                {
                    "message_id": m["id"],
                    "psid": autor["id"],
                    "message": m.get("message", ""),
                    "created_time": m["created_time"],
                }
            )
    return out


def processar_dms(page_id: str, page_token: str) -> list[Lead]:
    """Pipeline B: DMs com keyword → resposta automática."""
    s = _sessao()
    historico = _carregar_historico()
    leads: list[Lead] = []
    for dm in _listar_conversas_recentes(page_id, page_token=page_token, s=s):
        if not _match_keyword(dm["message"]):
            continue
        if _origem_ja_processada(historico, dm["message_id"]):
            continue
        if _usuario_em_cooldown(historico, dm["psid"]):
            continue
        nome = _buscar_nome(dm["psid"], page_token=page_token, s=s)
        texto = random.choice(DM_REPLY_MENSAGENS).format(nome=nome)
        try:
            _enviar_dm_direta(dm["psid"], texto, page_token=page_token, s=s)
        except Exception as exc:  # noqa: BLE001
            print(f"  erro em dm {dm['message_id']}: {exc}")
            continue
        lead = Lead(
            tipo="dm",
            user_id=dm["psid"],
            nome=nome,
            origem_id=dm["message_id"],
            mensagem_enviada=texto,
            quando=datetime.now(timezone.utc).isoformat(),
        )
        historico.append(asdict(lead))
        leads.append(lead)
    if leads:
        _salvar_historico(historico)
    return leads


# =============================================================================
# Commit helpers
# =============================================================================


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_historico(mensagem: str) -> None:
    _run_git("config", "user.email", "actions@github.com")
    _run_git("config", "user.name", "Laura Schmidt Bot")
    _run_git("add", "data/leads_atendidos.json")
    code, out = _run_git("status", "--porcelain", "data/leads_atendidos.json")
    if code != 0 or not out:
        return
    code, out = _run_git("commit", "-m", mensagem)
    if code == 0:
        _run_git("push")


def main() -> int:
    page_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    if not page_token or not page_id:
        print("ERRO: defina FACEBOOK_PAGE_ACCESS_TOKEN e FACEBOOK_PAGE_ID.", file=sys.stderr)
        return 2

    agora = datetime.now(timezone.utc).isoformat()
    print(f"=== Lead Capture — {agora} ===")

    print("\n[Pipeline A] Comment Reply")
    try:
        leads_a = processar_comentarios(page_id, page_token)
        print(f"  Novos leads: {len(leads_a)}")
        for l in leads_a:
            print(f"   - {l.nome} ({l.user_id[:12]}...): {l.mensagem_enviada[:60]}...")
    except Exception as exc:  # noqa: BLE001
        print(f"  ERRO: {exc}")
        leads_a = []

    print("\n[Pipeline B] DM Auto-Reply")
    try:
        leads_b = processar_dms(page_id, page_token)
        print(f"  Novos leads: {len(leads_b)}")
        for l in leads_b:
            print(f"   - {l.nome} ({l.user_id[:12]}...): {l.mensagem_enviada[:60]}...")
    except Exception as exc:  # noqa: BLE001
        print(f"  ERRO: {exc}")
        leads_b = []

    total = len(leads_a) + len(leads_b)
    if total > 0:
        commit_historico(
            f"bot: {total} leads capturados ({len(leads_a)} coment + {len(leads_b)} dm)"
        )
    print(f"\nTotal: {total} leads neste run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
