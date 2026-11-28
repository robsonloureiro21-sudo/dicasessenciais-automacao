"""Gera um documento com os links dos posts da Fanpage de um dia.

Usado pelo Robson no dia seguinte (D+1) pra distribuir os links nos
grupos de receitas via Plubee + iXbrowse.

Formatos gerados em docs/links/ (acessíveis pelo GitHub Pages):
  - links-YYYY-MM-DD.txt  — só links, 1 por linha (colar direto na Plubee)
  - links-YYYY-MM-DD.md   — tabela com hora, receita e link (leitura humana)

A URL dos posts é construída no formato de atalho:
    https://facebook.com/{post_id}
que o Facebook redireciona automaticamente pra URL canônica do post.

Uso:
    python gerar_links_do_dia.py              # gera do dia atual
    python gerar_links_do_dia.py 2026-11-23   # gera de uma data específica
    python gerar_links_do_dia.py ontem        # atalho para D-1
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BV = timezone(timedelta(hours=-4))
HISTORICO_PATH = Path(__file__).parent.parent / "data" / "historico_posts.json"
DOCS_LINKS_DIR = Path(__file__).parent.parent / "docs" / "links"
INDEX_PATH = Path(__file__).parent.parent / "docs" / "links" / "index.html"


def _resolve_data(arg: str | None) -> date:
    if not arg:
        return datetime.now(BV).date()
    if arg.lower() in {"hoje", "today"}:
        return datetime.now(BV).date()
    if arg.lower() in {"ontem", "yesterday"}:
        return datetime.now(BV).date() - timedelta(days=1)
    return date.fromisoformat(arg)


def _slug_pra_titulo(slug: str) -> str:
    """'pave-napolitano' -> 'Pavê Napolitano'."""
    return slug.replace("-", " ").title()


def _posts_fb_do_dia(alvo: date) -> list[dict]:
    historico = json.loads(HISTORICO_PATH.read_text(encoding="utf-8"))
    out = []
    for p in historico:
        if p.get("canal") != "facebook_page":
            continue
        if p.get("tipo") != "receita":
            continue
        try:
            quando = datetime.fromisoformat(p["quando"]).astimezone(BV).date()
        except (KeyError, ValueError):
            continue
        if quando == alvo:
            out.append(p)
    out.sort(key=lambda x: x["quando"])
    return out


def _montar_url(post: dict) -> str:
    """Devolve a melhor URL disponível pro post.

    Preferência:
    1. permalink_fb (canônica, com /username/posts/pfbid...) — melhor pra
       distribuir nos grupos via Plubee; parece link humano.
    2. Shortcut facebook.com/{page_id}_{post_id} como fallback — também
       funciona, mas visualmente mais "robótico".
    """
    permalink = post.get("permalink_fb", "").strip()
    if permalink:
        return permalink
    pid = post.get("id_post_fb") or post.get("post_id") or ""
    return f"https://facebook.com/{pid}" if pid else ""


def gerar_txt(posts: list[dict]) -> str:
    """Formato mais simples pra colar na Plubee: 1 link por linha."""
    urls = [_montar_url(p) for p in posts]
    return "\n".join(u for u in urls if u)


def gerar_md(posts: list[dict], alvo: date) -> str:
    lines = [
        f"# Links Fanpage — {alvo.strftime('%d/%m/%Y')}",
        "",
        f"Total: **{len(posts)} posts** · gerado em {datetime.now(BV).strftime('%d/%m %H:%M BV')}",
        "",
        "| # | Hora | Receita | Link |",
        "|---|---|---|---|",
    ]
    for i, p in enumerate(posts, 1):
        quando = datetime.fromisoformat(p["quando"]).astimezone(BV).strftime("%H:%M")
        receita = _slug_pra_titulo(p["id"])
        url = _montar_url(p) or "—"
        lines.append(f"| {i} | {quando} | {receita} | {url} |")
    return "\n".join(lines) + "\n"


def _gerar_pagina_html(posts: list[dict], alvo: date) -> str:
    rows = []
    for i, p in enumerate(posts, 1):
        quando = datetime.fromisoformat(p["quando"]).astimezone(BV).strftime("%H:%M")
        receita = _slug_pra_titulo(p["id"])
        url = _montar_url(p)
        rows.append(f"""
        <tr>
          <td>{i}</td>
          <td class="t">{quando}</td>
          <td>{receita}</td>
          <td class="u"><input readonly value="{url}" onclick="this.select()"></td>
          <td><button class="cp" data-url="{url}">Copiar</button></td>
        </tr>""")
    todos = "\n".join(u for u in (_montar_url(p) for p in posts) if u)
    data_br = alvo.strftime("%d/%m/%Y")
    return f"""<!doctype html>
<html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Links Fanpage {data_br}</title>
<style>
:root{{color-scheme:dark;--bg:#0b0f14;--surface:#121823;--border:#2a3448;--fg:#e6ebf3;--muted:#8b94a8;--accent:#22c55e}}
*{{box-sizing:border-box}}body{{margin:0;padding:24px;font:14px/1.5 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--fg)}}
.wrap{{max-width:900px;margin:0 auto}}
h1{{margin:0 0 4px;font-size:1.4rem}}.sub{{color:var(--muted);margin-bottom:24px}}
table{{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--border);border-radius:8px;overflow:hidden}}
th,td{{padding:10px 12px;text-align:left;border-bottom:1px solid var(--border);vertical-align:middle}}
th{{background:#1a2331;font-size:.75rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:600}}
tr:last-child td{{border-bottom:none}}
td.t{{font-family:'SF Mono',Menlo,monospace;color:var(--muted);font-weight:600}}
td.u input{{width:100%;background:transparent;border:1px solid var(--border);color:var(--fg);padding:6px 8px;border-radius:6px;font:12px/1.4 monospace}}
button.cp{{background:var(--accent);color:#000;border:none;padding:6px 12px;border-radius:6px;font-weight:600;cursor:pointer}}
button.cp:hover{{opacity:.9}}button.cp.ok{{background:#3b82f6;color:#fff}}
.all-btn{{margin:24px 0;padding:12px 20px;background:var(--surface);border:1px solid var(--accent);color:var(--accent);border-radius:8px;cursor:pointer;font-weight:600;font-size:.9rem;width:100%}}
.all-btn:hover{{background:var(--accent);color:#000}}
.foot{{margin-top:32px;color:var(--muted);font-size:.75rem;text-align:center}}
.foot a{{color:var(--accent)}}
.back{{display:inline-block;margin-bottom:16px;color:var(--muted);font-size:.85rem;text-decoration:none}}
.back:hover{{color:var(--fg)}}
</style></head><body>
<div class="wrap">
<a href="./" class="back">← todos os dias</a>
<h1>Links Fanpage · {data_br}</h1>
<p class="sub">{len(posts)} posts pra distribuir nos grupos via Plubee/iXbrowse</p>

<button class="all-btn" onclick="copyAll()">📋 Copiar todos os {len(posts)} links de uma vez</button>

<table><thead><tr><th>#</th><th>Hora</th><th>Receita</th><th>Link do post</th><th></th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>

<p class="foot">gerado em {datetime.now(BV).strftime("%d/%m %H:%M BV")} · <a href="../">voltar ao dashboard</a></p>
</div>

<textarea id="all" style="position:fixed;left:-9999px">{todos}</textarea>
<script>
document.querySelectorAll("button.cp").forEach(b=>{{
  b.addEventListener("click",()=>{{
    navigator.clipboard.writeText(b.dataset.url).then(()=>{{
      b.textContent="Copiado ✓";b.classList.add("ok");
      setTimeout(()=>{{b.textContent="Copiar";b.classList.remove("ok");}},1500);
    }});
  }});
}});
function copyAll(){{
  const t=document.getElementById("all");
  t.select();t.setSelectionRange(0,99999);
  navigator.clipboard.writeText(t.value);
  const b=document.querySelector(".all-btn");
  const orig=b.textContent;
  b.textContent="✓ Copiado todos os links";
  setTimeout(()=>b.textContent=orig,2000);
}}
</script>
</body></html>
"""


def _gerar_index(dias: list[tuple[date, int]]) -> str:
    """Página index listando os dias disponíveis."""
    linhas = []
    for d, n in sorted(dias, reverse=True):
        href = f"./links-{d.isoformat()}.html"
        linhas.append(
            f'<li><a href="{href}">{d.strftime("%d/%m/%Y")}</a> '
            f'<span class="n">· {n} posts</span></li>'
        )
    hoje = datetime.now(BV).strftime("%d/%m %H:%M BV")
    return f"""<!doctype html>
<html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Links Fanpage — Dicas Essenciais</title>
<style>
:root{{color-scheme:dark;--bg:#0b0f14;--surface:#121823;--border:#2a3448;--fg:#e6ebf3;--muted:#8b94a8;--accent:#22c55e}}
*{{box-sizing:border-box}}body{{margin:0;padding:24px;font:14px/1.5 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--fg)}}
.wrap{{max-width:600px;margin:0 auto}}
h1{{font-size:1.4rem;margin:0 0 4px}}.sub{{color:var(--muted);margin-bottom:24px}}
ul{{list-style:none;padding:0;background:var(--surface);border:1px solid var(--border);border-radius:8px}}
li{{padding:14px 18px;border-bottom:1px solid var(--border)}}
li:last-child{{border-bottom:none}}
li a{{color:var(--fg);text-decoration:none;font-weight:600}}
li a:hover{{color:var(--accent)}}
.n{{color:var(--muted);font-weight:400;font-size:.85rem;margin-left:8px}}
.foot{{margin-top:32px;color:var(--muted);font-size:.75rem;text-align:center}}
.foot a{{color:var(--accent)}}
</style></head><body>
<div class="wrap">
<h1>Links Fanpage</h1>
<p class="sub">Links do Facebook pra distribuir nos grupos via Plubee/iXbrowse</p>
<ul>{"".join(linhas) if linhas else "<li>Nenhum dia disponível</li>"}</ul>
<p class="foot">atualizado {hoje} · <a href="../">voltar ao dashboard</a></p>
</div>
</body></html>
"""


def main(arg: str | None = None) -> int:
    alvo = _resolve_data(arg)
    posts = _posts_fb_do_dia(alvo)

    print(f"Data alvo: {alvo.isoformat()}")
    print(f"Posts Facebook encontrados: {len(posts)}")

    if not posts:
        print("Nenhum post encontrado — nada a gerar.")
        # Mas ainda assim regenera o index (caso tenha sumido um dia antigo)

    DOCS_LINKS_DIR.mkdir(parents=True, exist_ok=True)

    if posts:
        base = DOCS_LINKS_DIR / f"links-{alvo.isoformat()}"
        base.with_suffix(".txt").write_text(gerar_txt(posts) + "\n", encoding="utf-8")
        base.with_suffix(".md").write_text(gerar_md(posts, alvo), encoding="utf-8")
        base.with_suffix(".html").write_text(_gerar_pagina_html(posts, alvo), encoding="utf-8")
        print(f"Gerado: {base.name}.txt, .md, .html")

    # Regenera index listando todos os dias disponíveis
    dias: list[tuple[date, int]] = []
    for arquivo in DOCS_LINKS_DIR.glob("links-*.html"):
        try:
            d = date.fromisoformat(arquivo.stem.replace("links-", ""))
            postos = _posts_fb_do_dia(d)
            if postos:
                dias.append((d, len(postos)))
        except ValueError:
            continue
    INDEX_PATH.write_text(_gerar_index(dias), encoding="utf-8")
    print(f"Index atualizado com {len(dias)} dias")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(main(arg))
