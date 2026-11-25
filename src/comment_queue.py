"""Fila de comentários em 2 fases.

Estratégia (herdada da operação pré-automação do Robson):

  FASE 1 — Comentário SEM link
    Logo após o post (30-90 min depois), a Fanpage publica o primeiro
    comentário no próprio post contendo APENAS o CTA, sem URL. O post
    permanece "limpo" aos olhos do Facebook — sem link no corpo, sem
    link no primeiro comentário — e o alcance orgânico inicial é
    preservado.

  FASE 2 — Edição do comentário INJETANDO o link
    Entre 5h e 6h depois do post, a Fanpage EDITA o mesmo comentário,
    adicionando a URL após o CTA. Como o post já capturou sua audiência
    orgânica inicial, a injeção do link posteriormente tem impacto
    muito menor no alcance.

Formato do item na fila (`comentarios_pendentes.json`):
  {
    "post_id": "100252...",
    "page_id": "...",
    "receita_slug": "pave-napolitano",
    "texto_sem_link": "Manda SIM e veja a receita aqui 👇",
    "texto_com_link": "Manda SIM e veja a receita aqui 👇\\nhttps://...",
    "publicar_em": "2026-11-23T14:30:00-04:00",
    "editar_em": "2026-11-23T19:00:00-04:00",
    "comment_id": null,      # preenchido após Fase 1
    "criado_em": "2026-11-23T13:45:00-04:00",
    "tentativas_publicar": 0,
    "tentativas_editar": 0,
    "ultimo_erro": null
  }

O arquivo processar_pendentes() roda a cada 15 min pelo cron:
  - Se comment_id=null e publicar_em≤agora → publica (Fase 1)
  - Se comment_id!=null e editar_em≤agora → edita (Fase 2)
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

from facebook_page_poster import editar_comentario, postar_comentario
from scheduler import BOA_VISTA, _carregar_config

QUEUE_PATH = Path(__file__).parent.parent / "data" / "comentarios_pendentes.json"
HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_comentarios.json"


def _edicao_com_link_ativa() -> bool:
    """Lê do config se a fase 2 (editar comentário com link) está ativa."""
    try:
        cfg = _carregar_config()
        return bool(cfg["canais"]["facebook_page"].get("editar_comentario_com_link", True))
    except (KeyError, Exception):
        return True  # default: ativa (comportamento histórico)

# Fase 1: publicar comentário SEM link (2-5 min após o post, natural)
DELAY_PUBLICAR_MIN = 2      # min após o post
DELAY_PUBLICAR_MAX = 5      # min após o post

# Fase 2: editar adicionando o link (>3h após o post)
DELAY_EDITAR_MIN = 3 * 60       # min após o post (3h)
DELAY_EDITAR_MAX = 3 * 60 + 45  # min após o post (3h45)

HORA_INICIO_SEGURA = time(7, 0)
HORA_FIM_SEGURA = time(23, 0)


@dataclass
class ComentarioPendente:
    post_id: str
    page_id: str
    receita_slug: str
    texto_sem_link: str
    texto_com_link: str
    publicar_em: str
    editar_em: str
    comment_id: str | None
    criado_em: str
    tentativas_publicar: int = 0
    tentativas_editar: int = 0
    ultimo_erro: str | None = None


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
    """Se cair fora de 07h-23h, empurra pra 07h da manhã seguinte."""
    hora = dt.time()
    if hora < HORA_INICIO_SEGURA:
        return dt.replace(hour=7, minute=random.randint(0, 45), second=random.randint(0, 59))
    if hora > HORA_FIM_SEGURA:
        amanha = dt + timedelta(days=1)
        return amanha.replace(hour=7, minute=random.randint(0, 59), second=random.randint(0, 59))
    return dt


def agendar(
    *,
    post_id: str,
    page_id: str,
    texto_sem_link: str,
    texto_com_link: str,
    receita_slug: str,
    agora: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Agenda o ciclo completo (publicar sem link + editar com link).

    Retorna (quando_publica, quando_edita) para log.
    """
    agora = agora or _agora_local()
    publicar_em = _ajusta_para_janela_humana(
        agora + timedelta(minutes=random.randint(DELAY_PUBLICAR_MIN, DELAY_PUBLICAR_MAX))
    )
    # Garante que a edição é SEMPRE após a publicação (com margem)
    editar_em = _ajusta_para_janela_humana(
        agora + timedelta(minutes=random.randint(DELAY_EDITAR_MIN, DELAY_EDITAR_MAX))
    )
    if editar_em <= publicar_em + timedelta(hours=2):
        editar_em = publicar_em + timedelta(hours=random.randint(4, 5),
                                            minutes=random.randint(0, 59))
        editar_em = _ajusta_para_janela_humana(editar_em)

    fila: list[dict] = _carregar(QUEUE_PATH, [])
    item = ComentarioPendente(
        post_id=post_id,
        page_id=page_id,
        receita_slug=receita_slug,
        texto_sem_link=texto_sem_link,
        texto_com_link=texto_com_link,
        publicar_em=publicar_em.isoformat(),
        editar_em=editar_em.isoformat(),
        comment_id=None,
        criado_em=agora.isoformat(),
    )
    fila.append(asdict(item))
    _salvar(QUEUE_PATH, fila)
    return publicar_em, editar_em


def _parse_iso(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(s).astimezone(BOA_VISTA)
    except (ValueError, TypeError):
        return None


def processar_pendentes(*, page_token: str, agora: datetime | None = None) -> dict:
    """Processa fase 1 e fase 2 dos comentários pendentes.

    Retorna {'publicados': int, 'editados': int, 'falhas': int}.
    """
    agora = agora or _agora_local()
    fila: list[dict] = _carregar(QUEUE_PATH, [])
    if not fila:
        return {"publicados": 0, "editados": 0, "falhas": 0}

    remanescentes: list[dict] = []
    historico: list[dict] = _carregar(HISTORICO_PATH, [])
    publicados = 0
    editados = 0
    falhas = 0
    pulados_por_pausa = 0
    editar_ativo = _edicao_com_link_ativa()

    for item in fila:
        comment_id = item.get("comment_id")

        # ---- Fase 2: Editar (comentário já publicado) ----
        if comment_id:
            editar_em = _parse_iso(item.get("editar_em", ""))
            if not editar_em or editar_em > agora:
                remanescentes.append(item)
                continue

            # Se a edição com link está pausada no config, encerra o ciclo
            # sem editar — o comentário SEM link já foi publicado na fase 1.
            if not editar_ativo:
                historico.append({
                    **item,
                    "status": "pausado_sem_edicao",
                    "quando_pausado": agora.isoformat(),
                })
                pulados_por_pausa += 1
                continue

            try:
                editar_comentario(
                    comment_id, item["texto_com_link"], page_token=page_token,
                )
                historico.append({
                    **item,
                    "editado_em": agora.isoformat(),
                    "status": "editado_com_link",
                })
                editados += 1
                # Ciclo completo — item sai da fila (não vai pra remanescentes)
            except Exception as exc:  # noqa: BLE001
                item["tentativas_editar"] = item.get("tentativas_editar", 0) + 1
                item["ultimo_erro"] = f"editar: {exc}"
                if item["tentativas_editar"] >= 5:
                    historico.append({
                        **item, "status": "falha_editar",
                    })
                    falhas += 1
                else:
                    remanescentes.append(item)
            continue

        # ---- Fase 1: Publicar comentário SEM link ----
        publicar_em = _parse_iso(item.get("publicar_em", ""))
        if not publicar_em or publicar_em > agora:
            remanescentes.append(item)
            continue

        try:
            resultado = postar_comentario(
                item["post_id"], item["texto_sem_link"], page_token=page_token,
            )
            comment_id_novo = resultado.get("id")
            if not comment_id_novo:
                raise RuntimeError(f"resposta sem id: {resultado}")
            item["comment_id"] = comment_id_novo
            item["publicado_em"] = agora.isoformat()
            publicados += 1
            # Item permanece na fila (ainda precisa de edição)
            remanescentes.append(item)
        except Exception as exc:  # noqa: BLE001
            item["tentativas_publicar"] = item.get("tentativas_publicar", 0) + 1
            item["ultimo_erro"] = f"publicar: {exc}"
            if item["tentativas_publicar"] >= 5:
                historico.append({**item, "status": "falha_publicar"})
                falhas += 1
            else:
                remanescentes.append(item)

    _salvar(QUEUE_PATH, remanescentes)
    _salvar(HISTORICO_PATH, historico)
    return {
        "publicados": publicados,
        "editados": editados,
        "falhas": falhas,
        "pulados_por_pausa": pulados_por_pausa,
    }


def _run_git(*args: str) -> tuple[int, str]:
    r = subprocess.run(
        ["git", *args], capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def commit_fila(mensagem: str) -> None:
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
    a_publicar = 0
    a_editar = 0
    for i in fila:
        if i.get("comment_id"):
            t = _parse_iso(i.get("editar_em", ""))
            if t and t <= agora:
                a_editar += 1
        else:
            t = _parse_iso(i.get("publicar_em", ""))
            if t and t <= agora:
                a_publicar += 1

    print(f"Agora (BV): {agora.strftime('%Y-%m-%d %H:%M')}")
    print(f"Fila: {len(fila)} itens | {a_publicar} a publicar | {a_editar} a editar")

    if not _edicao_com_link_ativa():
        print("⚠️ Edição com link PAUSADA no config (fase 2 desativada)")

    resultado = processar_pendentes(page_token=page_token, agora=agora)
    print(f"Publicados (fase 1): {resultado['publicados']}")
    print(f"Editados  (fase 2): {resultado['editados']}")
    if resultado.get("pulados_por_pausa"):
        print(f"Pulados por pausa:  {resultado['pulados_por_pausa']}")
    if resultado["falhas"]:
        print(f"Falhas definitivas: {resultado['falhas']}")

    tem_mudanca = (resultado["publicados"] or resultado["editados"]
                   or resultado.get("pulados_por_pausa"))
    if tem_mudanca:
        partes = []
        if resultado["publicados"]:
            partes.append(f"{resultado['publicados']} publicados")
        if resultado["editados"]:
            partes.append(f"{resultado['editados']} editados com link")
        if resultado.get("pulados_por_pausa"):
            partes.append(f"{resultado['pulados_por_pausa']} finalizados (edição pausada)")
        commit_fila(f"bot: comentários fanpage — {', '.join(partes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
