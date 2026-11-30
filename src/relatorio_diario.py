"""Relatório diário combinado: virais em alta + analytics da Fanpage.

Dispara 06:00 BV (10:00 UTC) via GitHub Actions. Envia pro Telegram
pessoal do Robson (chat privado com o bot — não é o canal público).

Requer:
    TELEGRAM_BOT_TOKEN          — mesmo bot do canal
    TELEGRAM_CHAT_ID_PESSOAL    — chat privado com o Robson
    FACEBOOK_PAGE_ACCESS_TOKEN  — Page Token da Inspire Sabor & Vida
    FACEBOOK_PAGE_ID            — 100252632672159 (Inspire)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

import analytics_fanpage
import telegram_poster
import viral_discovery
from scheduler import BOA_VISTA
from sitemap_reader import get_receitas


def _escape_md(texto: str) -> str:
    """Escape BÁSICO pra parse_mode=Markdown (modo simples, não v2)."""
    return (
        (texto or "")
        .replace("*", "·")
        .replace("_", " ")
        .replace("`", "'")
        .replace("[", "(")
        .replace("]", ")")
    )


def formatar_virais(virais: list, limite: int = 10) -> str:
    """Seção de virais do relatório."""
    if not virais:
        return "_(sem virais hoje — fontes externas vazias ou offline)_\n"
    linhas = []
    for i, v in enumerate(virais[:limite], 1):
        titulo = _escape_md(v.titulo)
        plataforma = _escape_md(v.plataforma)
        metrica = _escape_md(v.metrica)
        status = v.status_blog
        linhas.append(f"*{i}. 🥘 {titulo}*")
        linhas.append(f"   📱 {plataforma} • {metrica}")
        linhas.append(f"   📝 {status}")
        if v.link:
            linhas.append(f"   🔗 [ver original]({v.link})")
        linhas.append("")
    return "\n".join(linhas)


def formatar_analytics(sumario, posts_recentes) -> str:
    """Seção de performance da Fanpage."""
    if sumario.total_posts == 0:
        return "_(sem posts nos últimos 7 dias)_\n"

    linhas = [
        f"📊 Posts últimos 7 dias: *{sumario.total_posts}*",
        f"❤️ Reações totais: *{sumario.total_reacoes}*",
        f"💬 Comentários totais: *{sumario.total_comentarios}*",
        f"🔁 Compartilhamentos: *{sumario.total_shares}*",
        f"📈 Engajamento médio: *{sumario.engajamento_medio:.1f}* por post",
        "",
    ]
    if sumario.melhor_post:
        p = sumario.melhor_post
        linhas.append(f"🏆 *Melhor post da semana:*")
        linhas.append(f"   _{_escape_md(p.titulo_curto)}_")
        linhas.append(
            f"   ❤️ {p.reactions}  💬 {p.comments}  🔁 {p.shares}"
            f"  →  Σ *{p.engajamento}*"
        )
        linhas.append("")
    if posts_recentes:
        linhas.append(f"🆕 *Posts últimas 24h:* {len(posts_recentes)}")
        for p in posts_recentes[:3]:
            linhas.append(
                f"   • _{_escape_md(p.titulo_curto)}_ "
                f"— ❤️ {p.reactions}  💬 {p.comments}  🔁 {p.shares}"
            )
        linhas.append("")
    return "\n".join(linhas)


def montar_relatorio(virais, sumario, posts_24h) -> str:
    hoje = datetime.now(BOA_VISTA)
    partes = [
        f"📊 *RELATÓRIO DIÁRIO*",
        f"🗓️ {hoje.strftime('%d/%m/%Y')} ({hoje.strftime('%A').capitalize()})",
        "",
        "━━━━━━━━━━━━━━━━━━━",
        "🔥 *TOP 10 VIRAIS DO DIA*",
        "━━━━━━━━━━━━━━━━━━━",
        "",
        formatar_virais(virais, limite=10),
        "━━━━━━━━━━━━━━━━━━━",
        "📈 *PERFORMANCE FANPAGE*",
        "━━━━━━━━━━━━━━━━━━━",
        "",
        formatar_analytics(sumario, posts_24h),
        "━━━━━━━━━━━━━━━━━━━",
        "💡 _Dica: escolha uma receita viral que ainda não está no blog e cria o post hoje!_",
    ]
    return "\n".join(partes)


def _dividir_mensagens_telegram(texto: str, limite: int = 4000) -> list[str]:
    """Telegram limita mensagens em 4096 chars. Quebra em pedaços seguros."""
    if len(texto) <= limite:
        return [texto]
    partes = []
    buffer = ""
    for linha in texto.splitlines(keepends=True):
        if len(buffer) + len(linha) > limite:
            partes.append(buffer)
            buffer = ""
        buffer += linha
    if buffer:
        partes.append(buffer)
    return partes


def main() -> int:
    page_token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_pessoal = os.environ.get("TELEGRAM_CHAT_ID_PESSOAL", "").strip()

    print("=== 1) Analytics da Fanpage ===")
    sumario = analytics_fanpage.Sumario()
    posts_24h: list = []
    if page_token and page_id:
        try:
            posts = analytics_fanpage.listar_posts_recentes(
                page_id, page_token, dias=7, limite=50,
            )
            sumario = analytics_fanpage.sumarizar(posts)
            posts_24h = analytics_fanpage.filtrar_recentes(posts, horas=24)
            print(f"  {sumario.total_posts} posts, engajamento médio {sumario.engajamento_medio:.1f}")
        except Exception as exc:  # noqa: BLE001
            print(f"  ⚠️ erro em analytics: {exc}")
    else:
        print("  ⚠️ FACEBOOK_PAGE_ACCESS_TOKEN ou _ID ausente — analytics pulado")

    print("\n=== 2) Garimpagem de virais ===")
    virais = viral_discovery.garimpar_todas_fontes()

    print("\n=== 3) Cross-check com blog ===")
    try:
        receitas_blog = get_receitas()
        slugs_blog = {r.slug for r in receitas_blog}
        viral_discovery.cross_check_blog(virais, slugs_blog)
        com_match = sum(1 for v in virais if v.no_blog)
        print(f"  {com_match} já no blog, {len(virais) - com_match} novos")
    except Exception as exc:  # noqa: BLE001
        print(f"  ⚠️ erro no sitemap: {exc}")

    print("\n=== 4) Montar relatório ===")
    msg = montar_relatorio(virais, sumario, posts_24h)
    print(f"  {len(msg)} chars")

    print("\n=== 5) Enviar pro Telegram ===")
    if not bot_token or not chat_pessoal:
        print("  ⚠️ TELEGRAM_BOT_TOKEN ou _CHAT_ID_PESSOAL ausente — só mostra no stdout:")
        print(msg)
        return 0

    partes = _dividir_mensagens_telegram(msg)
    for i, parte in enumerate(partes, 1):
        print(f"  parte {i}/{len(partes)} ({len(parte)} chars)")
        telegram_poster.enviar_mensagem(
            parte, bot_token=bot_token, channel_id=chat_pessoal,
        )
    print("  ✅ enviado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
