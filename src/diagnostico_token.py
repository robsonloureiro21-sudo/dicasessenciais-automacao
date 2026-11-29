"""Diagnostica o Page Access Token: mostra permissões, modo do app e usuário.

Rodar via workflow_dispatch pra entender por que o Facebook não retorna
`from` nos comentários de leitores. Sinais que esse script revela:

1. `scopes` do token — precisa incluir pages_read_user_content.
2. Metadata do token (modo do app: development vs live).
3. Quem é o "me" do token (confirma que é um Page Token válido).
4. Pega um comentário recente e mostra se vem com from ou sem.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

FB_API = "https://graph.facebook.com/v21.0/{path}"


def _pprint(label: str, data) -> None:
    print(f"\n━━━ {label} ━━━")
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main() -> int:
    page_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    if not page_token or not page_id:
        print("ERRO: defina FACEBOOK_PAGE_ACCESS_TOKEN e FACEBOOK_PAGE_ID", file=sys.stderr)
        return 2

    s = requests.Session()

    # 1) debug_token — mostra scopes, tipo e app_id do token
    print("1. Inspecionando o Page Token (debug_token)...")
    resp = s.get(
        FB_API.format(path="debug_token"),
        params={"input_token": page_token, "access_token": page_token},
        timeout=30,
    )
    debug = resp.json().get("data", {})
    _pprint("debug_token.data", debug)
    scopes = debug.get("scopes") or []
    print(f"\n→ Tipo: {debug.get('type')}")
    print(f"→ App ID: {debug.get('app_id')}")
    print(f"→ Valid: {debug.get('is_valid')}")
    print(f"→ Scopes ({len(scopes)}): {', '.join(scopes)}")
    for necessaria in ("pages_messaging", "pages_read_engagement", "pages_read_user_content"):
        marcador = "✅" if necessaria in scopes else "❌ FALTANDO"
        print(f"   {marcador} {necessaria}")

    # 2) /me do token (tem que ser a Fanpage)
    print("\n2. Identidade do token (/me)...")
    resp = s.get(
        FB_API.format(path="me"),
        params={"fields": "id,name,category", "access_token": page_token},
        timeout=30,
    )
    _pprint("me", resp.json())

    # 3) Dados do app (modo: development vs live)
    app_id = debug.get("app_id")
    if app_id:
        print(f"\n3. Status do app {app_id}...")
        resp = s.get(
            FB_API.format(path=app_id),
            params={
                "fields": "id,name,namespace,link,category,company",
                "access_token": page_token,
            },
            timeout=30,
        )
        _pprint("app", resp.json())

    # 4) Um comentário real do feed, pra ver se o from vem ou não
    print("\n4. Pegando um comentário real do feed pra conferir o from...")
    since = int((datetime.now(timezone.utc) - timedelta(hours=48)).timestamp())
    resp = s.get(
        FB_API.format(path=f"{page_id}/feed"),
        params={
            "fields": "id,created_time,comments.limit(5){id,from,message,created_time}",
            "since": since,
            "limit": 10,
            "access_token": page_token,
        },
        timeout=30,
    )
    data = resp.json()
    if "error" in data:
        _pprint("feed ERRO", data["error"])
        return 3

    posts = data.get("data", [])
    print(f"Posts encontrados: {len(posts)}")
    for post in posts:
        comentarios = ((post.get("comments") or {}).get("data")) or []
        if not comentarios:
            continue
        print(f"\n  POST {post['id']}  — {len(comentarios)} comentário(s)")
        for c in comentarios:
            tem_from = "from" in c and c["from"] is not None
            autor = c.get("from") or {}
            print(f"    - id={c['id']}")
            print(f"      from presente? {'SIM' if tem_from else 'NÃO'}")
            if tem_from:
                print(f"      from = {autor}")
            print(f"      message = {c.get('message', '')[:80]!r}")

    print("\n✅ Diagnóstico concluído.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
