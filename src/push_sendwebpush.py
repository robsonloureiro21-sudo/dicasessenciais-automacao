"""Cliente da API SendWebPush pra automação de campanhas de notificação push.

A ferramenta SendWebPush (https://sendwebpush.com) coleta inscrições de
push no blog dicasessenciais.net e envia notificações pros navegadores
dos inscritos. Hoje Robson tem ~213 inscritos (90% BR, resto Portugal
e outros).

Este módulo automatiza a criação de campanhas via API REST. Documentação
oficial: https://sendwebpush.com/api/docs (ou dashboard → API).

Endpoints usados:
  GET /api/client/domain        → lista domínios da conta
  POST /api/client/create-push  → cria uma campanha push

Auth: Bearer token no header Authorization. Secret:
  SENDWEBPUSH_TOKEN             → token da conta (gerar em dashboard → API)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SWP_API_BASE = "https://sendwebpush.com/api/client"
HTTP_TIMEOUT = 30


def _sessao() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=3, backoff_factor=2,
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


@dataclass
class Dominio:
    id: int
    domain: str


def listar_dominios(token: str, *, sessao: requests.Session | None = None) -> list[Dominio]:
    """Lista todos os domínios cadastrados na conta.

    A API retorna ou (a) a lista direta ou (b) um envelope {"data": [...]}
    dependendo da versão. Trata os dois casos. Nome do campo pode ser
    "domain", "name", "url" ou "host" dependendo da versão da API.
    """
    s = sessao or _sessao()
    r = s.get(
        f"{SWP_API_BASE}/domain",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        timeout=HTTP_TIMEOUT,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Erro ao listar domínios: HTTP {r.status_code} — {r.text[:200]}")
    data = r.json()
    # Debug: imprime estrutura real da resposta
    print(f"  [debug] resposta /domain: {str(data)[:500]}")
    # Aceita tanto envelope {"data": [...]} quanto lista direta [...]
    if isinstance(data, dict):
        items = data.get("data", data.get("domains", []))
    else:
        items = data
    if not isinstance(items, list):
        raise RuntimeError(f"Resposta inesperada de /domain: {data!r}")
    # Nome do campo "domínio" pode variar
    out: list[Dominio] = []
    for d in items:
        dom_id = d.get("id") or d.get("domain_id")
        dom_name = (
            d.get("domain")
            or d.get("name")
            or d.get("url")
            or d.get("host")
            or d.get("domain_name")
        )
        if not dom_id or not dom_name:
            print(f"  [aviso] item sem id/nome reconhecido: {d}")
            continue
        out.append(Dominio(id=dom_id, domain=dom_name))
    return out


def encontrar_dominio_id(token: str, dominio: str) -> int:
    """Devolve o ID numérico do domínio informado (ex: 'dicasessenciais.net')."""
    for d in listar_dominios(token):
        if d.domain.lower() == dominio.lower():
            return d.id
    raise RuntimeError(f"Domínio {dominio!r} não encontrado na conta SendWebPush")


def criar_push(
    token: str, *,
    title: str,
    body: str,
    link: str,
    icon: str,
    domain_ids: list[int],
    agendar_para: str | None = None,
    horario_local: bool = False,
    button_text: str | None = None,
    sessao: requests.Session | None = None,
    extras: dict[str, Any] | None = None,
) -> dict:
    """Cria uma campanha push via API.

    Resposta sucesso: {"success": true, "message": "Push criado com sucesso",
                        "data": {"id_push": 123, ...}}
    Resposta erro:    {"success": false, "message": "..."}

    Nomes dos campos descobertos inspecionando o HTML da interface web da
    SendWebPush (doc oficial lista só os 5 obrigatórios, mas estes extras
    têm nomes consistentes com os IDs da UI):

    - `agendar_para` → `date_schedule` ("YYYY-MM-DD HH:MM")
    - `horario_local` → `local_time` (bool). Com True, cada inscrito
      recebe no horário programado do FUSO HORÁRIO dele. Foi o que levou
      a Receita Leite de Pássaro a 19.23% CTR.
    - `button_text` → `button_text` (texto do botão opcional)

    `extras` é um dict pra parâmetros opcionais extras (is_recurring,
    ttl_seconds, etc). Vai mergeado por último.
    """
    s = sessao or _sessao()
    payload: dict[str, Any] = {
        "title": title[:50],      # limite comum de push notification
        "body": body[:120],       # limite comum de push notification
        "link": link,
        "icon": icon,
        "domains": domain_ids,
    }
    if agendar_para:
        payload["date_schedule"] = agendar_para
    if horario_local:
        payload["local_time"] = True
    if button_text:
        payload["button_text"] = button_text
    if extras:
        payload.update(extras)

    r = s.post(
        f"{SWP_API_BASE}/create-push",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=HTTP_TIMEOUT,
    )
    try:
        data = r.json()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"Resposta não-JSON ao criar push (HTTP {r.status_code}): {r.text[:200]}"
        ) from exc

    if not data.get("success"):
        raise RuntimeError(
            f"Push rejeitado pela API: {data.get('message', data)}"
        )
    return data


def main() -> int:
    """Teste manual: lista domínios + envia um push de teste."""
    import sys
    token = os.environ.get("SENDWEBPUSH_TOKEN", "").strip()
    if not token:
        print("ERRO: defina SENDWEBPUSH_TOKEN", file=sys.stderr)
        return 2

    print("=== Domínios cadastrados ===")
    try:
        doms = listar_dominios(token)
        for d in doms:
            print(f"  [{d.id}] {d.domain}")
    except Exception as exc:  # noqa: BLE001
        print(f"ERRO: {exc}", file=sys.stderr)
        return 3

    if "--enviar-teste" in sys.argv:
        dom_id = encontrar_dominio_id(token, "dicasessenciais.net")
        print(f"\n=== Enviando push de teste pro domínio {dom_id} ===")
        r = criar_push(
            token,
            title="Teste de automação",
            body="Essa é uma notificação de teste enviada via API. Pode ignorar.",
            link="https://dicasessenciais.net",
            icon="https://dicasessenciais.net/favicon.ico",
            domain_ids=[dom_id],
        )
        print(f"  ✅ {r.get('message')} — id_push={r.get('data', {}).get('id_push')}")
    else:
        print("\n(use --enviar-teste pra enviar um push de verdade)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
