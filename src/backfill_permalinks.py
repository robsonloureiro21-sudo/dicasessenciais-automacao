"""Backfill de permalink_url nos posts FB antigos do histórico.

Posts antigos no histórico_posts.json só têm `id_post_fb` (shortcut). Esse
script busca o `permalink_url` canônico (/username/posts/pfbid...) pra
cada um e salva no histórico, pra que o gerador de links use a URL
mais apresentável.

Uso:
    python backfill_permalinks.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from facebook_page_poster import obter_permalink

HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_posts.json"


def main() -> int:
    page_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    if not page_token:
        print("ERRO: FACEBOOK_PAGE_ACCESS_TOKEN ausente.", file=sys.stderr)
        return 2

    historico = json.loads(HISTORICO_PATH.read_text(encoding="utf-8"))
    sem_permalink = [
        p for p in historico
        if p.get("canal") == "facebook_page"
        and p.get("id_post_fb")
        and not p.get("permalink_fb")
    ]

    print(f"Posts FB total: {sum(1 for p in historico if p.get('canal') == 'facebook_page')}")
    print(f"Sem permalink: {len(sem_permalink)}")
    print()

    sucesso = 0
    falha = 0
    for p in sem_permalink:
        pid = p["id_post_fb"]
        slug = p.get("id", "?")
        permalink = obter_permalink(pid, page_token=page_token, verbose=True)
        if permalink:
            p["permalink_fb"] = permalink
            sucesso += 1
            print(f"  ✓ {slug}: {permalink[:80]}...")
        else:
            falha += 1
            print(f"  ✗ {slug}: não encontrado (post_id={pid})")

    if sucesso:
        HISTORICO_PATH.write_text(
            json.dumps(historico, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nAtualizado histórico: {sucesso} enriquecidos, {falha} falharam")
    else:
        print("\nNenhum permalink recuperado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
