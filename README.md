# Dicas Essenciais — Automação

Automação de distribuição de receitas do blog [dicasessenciais.net](https://dicasessenciais.net)
para múltiplos canais (Facebook Page, Telegram, Pinterest, grupos de Facebook via ixBrowser).

## Arquitetura

```
sitemap.xml do blog
       │
       ▼
┌─────────────────────┐
│ sitemap_reader      │ ← filtra receitas (ignora rascunhos, fora de nicho)
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ post_scheduler      │ ← sorteia receitas do dia, evita repetição
└──────────┬──────────┘
           │
    ┌──────┼──────┬──────┬────────┐
    ▼      ▼      ▼      ▼        ▼
 Telegram  FB    FB     Pinter.  ixBrowser
   Bot    Page   Grupo           (grupos)
```

## Rodando por partes

- **GitHub Actions** (agendador na nuvem, grátis): Telegram, Facebook Page, Pinterest
- **PC local**: ixBrowser (postagem nos 30 grupos Facebook)

## Status atual

- [x] Estrutura de leitura de sitemap
- [ ] Postagem Telegram
- [ ] Postagem Facebook Page (Graph API)
- [ ] Postagem Pinterest
- [ ] Orquestração ixBrowser (local)
