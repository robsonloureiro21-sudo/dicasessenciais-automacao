# Roadmap & Insights

Ideias que o Robson validou mas resolveu deixar pra implementar depois, junto
com o contexto completo pra retomar sem precisar lembrar de tudo. Ordem:
do mais próximo (quando o canal crescer um pouco) ao mais estratégico (quando
bater um certo volume).

---

## 🙏 MISSÃO: Blog de Orações em subdomínio (AdSense já aprovado)

**Status:** planejada, subdomínio e hospedagem definidos, aguardando criação do site
**Registrada em:** 07/12/2026

### Ideia
Criar um blog de orações em um subdomínio de dicasessenciais.net (definido:
`cafecomdeus.dicasessenciais.net`). O AdSense aprova o domínio raiz, então o
subdomínio entra monetizado sem nova revisão, e o `ads.txt` da raiz vale
também para ele. Usar o mesmo tema WordPress do blog de receitas.

### Site de referência
https://www.palavradedeus.info/ (WordPress). Estrutura analisada:
- Menu: Início, Oração do Dia, Proteção, Cura, Família, Salmos e Devoções,
  Todas as Orações, Quem Somos, Contato
- URLs de categoria `/category/<slug>/`, posts direto na raiz
- Post com ~900 palavras, ~6 imagens, posts relacionados, busca, comentários
- Rodapé completo: Privacidade, Cookies, Termos de Uso, Aviso Legal, LGPD
- Sem newsletter, WhatsApp, Telegram ou push (espaço pra se diferenciar)
- NÃO copiar: a home do modelo tem posts de empréstimo e apoio financeiro
  (arbitragem), arriscado pro AdSense

### Categorias planejadas
1. Oração do Dia
2. Proteção
3. Cura e Saúde
4. Família e Filhos
5. Gratidão
6. Prosperidade e Trabalho
7. Ansiedade e Paz
8. Orações da Manhã e da Noite
9. Santos e Padroeiros
10. Salmos e Devoções
11. Novenas e Terços
12. Datas Especiais (Natal, Páscoa, Quaresma)
13. **Testemunhos de Fé** (nome escolhido no lugar de "Milagres")

### Testemunhos de Fé: regras
- Preferir relatos reais enviados pelo público via formulário, revisados
  antes de publicar
- Aviso fixo na categoria: "Os relatos são experiências pessoais e não
  substituem acompanhamento médico, jurídico ou profissional."
- Tom de gratidão e superação, sem garantir resultado
- Não afirmar cura de doença grave nem dispensar tratamento médico
- Não prometer ganho financeiro
- Se a história for inventada, deixar claro que é inspiradora (parábola)
- Comentários moderados

### Cuidados com o AdSense (conta única)
- Violação no subdomínio pode limitar anúncios do domínio inteiro,
  inclusive o blog de receitas
- Evitar promessas de milagre, cura e "amarração"
- Conteúdo original, não copiado; começar com algumas dezenas de textos
  bem escritos antes de divulgar
- Manter páginas legais completas (privacidade, cookies, termos, aviso)

### Estratégia de tráfego (reaproveitar o que já funciona)
- Telegram com link preview direto no blog + CTA + BÔNUS de pesquisa (?s=)
- Push diário via SendWebPush (oração do dia às 08:00 local)
- Convidar o público a enviar o testemunho em post semanal

### Decisões tomadas (07/12/2026)
- Hospedagem: Hostinger (mesma do blog de receitas)
- Subdomínio: `cafecomdeus.dicasessenciais.net` (escolhido pelo Robson)
- Nome do blog sugerido: "Café com Deus: Oração do Dia" (colocar "oração" no
  título do site e nas páginas, pois o nome não tem a palavra)
- Alternativas descartadas: oracao, oracoes, palavradosenhor (parece o site
  modelo), meninodeus (sentido ambíguo)
- Antes de divulgar: pesquisar "Café com Deus" nas redes e no Google, é um
  nome popular no meio cristão e pode já ter perfis fortes

### Plano técnico (Hostinger)
1. hPanel > Domínios > Subdomínios: criar `cafecomdeus` (SSL grátis sai em
   alguns minutos)
2. Instalar WordPress no subdomínio, admin novo com senha forte, links
   permanentes `/%postname%/`
3. Instalar o mesmo tema (e tema filho) do blog de receitas, sem clonar o site
4. AdSense: mesmo código; `ads.txt` da raiz vale; conferir se o subdomínio
   aparece em Sites no painel do AdSense
5. Criar as 13 categorias e as páginas legais, aviso e formulário de
   Testemunhos de Fé; publicar 30+ orações originais antes de divulgar
6. Depois do site no ar: adaptar scripts (sitemap_reader, telegram_poster,
   push) pro novo domínio e adicionar o subdomínio no SendWebPush

### Pendências pra começar
- Robson criar o subdomínio e instalar o WordPress (passos 1 a 3)
- Decidir: canal Telegram novo ou o mesmo de receitas

---

## 🎁 Growth viral via indicação (ebook de recompensa)

**Status:** parked até o canal Telegram crescer o suficiente pra ter massa crítica
**Decisão original:** 02/12/2026
**Precondição pra retomar:** canal com pelo menos ~1.000 a 2.000 membros ativos

### Ideia
Transformar membros atuais em canal de aquisição via indicação. Fluxo:

1. Post semanal/quinzenal no canal perguntando "você tá gostando das receitas?"
2. Se sim, pede pra compartilhar o canal com 5 amigas
3. Lead manda print da partilha pro Robson
4. Robson envia ebook grátis como recompensa

### Base inspiracional
Print do WhatsApp que o Robson viu (meinformei.com.br). Mesmo padrão, mesmo
tom ("Você tá gostando das receitas querida?", "Suas amigas podem entrar no
grupo clicando no link abaixo"). A mecânica roda bem com público feminino
de receita porque tem alta propensão a compartilhar com amigas.

### Pré-requisitos já atendidos
- ✅ Robson já tem os ebooks prontos (confirmado 02/12)
- Templates de mensagens caso queira automatizar (ver "nível 2" abaixo)

### 3 níveis possíveis de implementação

**Nível 1 — Manual:** post manual, prints via DM, entrega manual do ebook.
Zero código. Começa hoje se quiser.

**Nível 2 — Semi-automático:** workflow dispara a mensagem 1x a cada 15 dias,
Robson ainda valida prints no manual. ~1-2h de código.

**Nível 3 — Totalmente automático:** criar bot do Telegram com rastreamento
de referidos via deep links (`t.me/BotReceitas?start=USERID`). Bot conta
quem convidou quem, valida que as amigas ficaram no canal por X dias,
dispara ebook automático via DM quando bate a meta. ~3-5 dias de dev,
precisa manter bot funcionando.

### Simulações de impacto (pra referência futura)
Supondo 5% dos membros participam, trazem ~3 amigas em média, 15% de
conversão real:

| Canal com | Novos/campanha | Novos/mês (campanhas semanais) |
|-----------|---------------|-------------------------------|
| 1.000 membros | ~22 | ~90 |
| 5.000 membros | ~110 | ~450 |
| 10.000 membros | ~220 | ~900 |

### Riscos a mitigar na hora de implementar
- Entrada e saída rápida → entregar ebook só após 7 dias de permanência das amigas
- Dilui valor se virar rotina → 1x/mês no máximo, nunca semanal
- Fraude (contas fake) → verificar engajamento das amigas
- Spam no canal → ratio máximo 1 post promocional pra cada 20 regulares

### Mecânicas de gamificação (quando for implementar)
Escala a recompensa pra incentivar quem traz mais:
- 5 amigas → ebook "20 Receitas Virais"
- 10 amigas → ebook + grupo VIP no Telegram
- 20 amigas → menção no canal ("Top Sharer do mês")

### Texto base pra reusar quando ativar
```
Oiê, amiga! 💕

Me conta: você tá amando as receitas do canal? 🥰

Se SIM, me ajuda a crescer essa família! 💖

✨ *PROMOÇÃO ESPECIAL*: 
Compartilhe o canal com 5 amigas e GANHE o e-book 
"20 Receitas Virais do Ano" (totalmente grátis 🎁)

👇 Compartilhe esse link:
https://t.me/laura_schmidt_receitas

📩 Depois de compartilhar, me manda print no inbox que te envio o e-book!
```

---

## 📊 Outros itens de roadmap já discutidos

### Reabastecer banco viral de imagens do Drive
Hoje o `preparar_post_fb.py` caiu no fallback de og:image porque todas as
~29 imagens do Drive foram usadas nos últimos 30 dias. Gerar 20-30 novas
imagens viralizadas via Nano Banana / Flow Studio pra reabastecer o pool.
Sessão de 2-3h com o Robson.

### Monitor de falhas dos workflows
Hoje o Robson só descobre que um workflow falhou quando olha o Telegram
e não chega mensagem (ex: cron pulado em 01/12). Implementar notificação
automática no Telegram privado quando qualquer workflow falhar ou não
rodar no horário esperado.

### TikTok como fonte no relatório diário
Adicionar TikTok scraper (TikTokApi ou similar) ao `viral_discovery.py`.
É onde o viral BR explode primeiro. Scrapers de TikTok são mais frágeis
que API oficial, então precisa tratar erro graciosamente.

### Pinterest API
Submeter app pra aprovação. Aprovação leva 3-7 dias. Pinterest é o 2º
maior nicho de receitas. Depois de aprovado, integrar em `viral_discovery.py`.

### Dashboard Analytics Fanpage
Página dedicada no dashboard GitHub Pages mostrando engajamento (reactions
+ comments + shares) ao longo de 30/60/90 dias. Gráfico de linha, top 10
posts, alerta quando um post **supera** a média (sinal de recuperação do
algoritmo).

### Analytics do Telegram (crescimento do canal)
Via Bot API: novos membros por dia, pico após DMs do Meta Agent, etc.
Hoje o Robson acompanha manual.

### Tagging de leads (CRM leve)
Hoje o Meta Business Agent captura preferência doce/salgada mas não
armazena. Criar lista local que registra cada lead e sua preferência
pra permitir segmentação futura (anúncios dirigidos).

### Google Analytics API no relatório diário
Integrar GA4 pra ver no relatório matutino: pageviews do dia anterior,
top 10 posts visitados, tráfego por fonte (Telegram vs Facebook vs
Google), comparação semanal.

### Renovação automática do User Token da Maira
Hoje o token dura 60 dias e precisa renovar manual. Workflow mensal que
avisa 7 dias antes do vencimento.

### Cron externo (fallback do GitHub Actions)
Se os crons do GitHub Actions voltarem a ser instáveis (como foi em
01/12), migrar os workflows críticos pra Google Cloud Scheduler
(confiabilidade 99.95%, 3 jobs gratuitos/mês).

---

## 🔒 Lembretes de manutenção

### Token da Maira (Facebook Graph API)
- User Token long-lived expira em: **29/01/2027** (~60 dias)
- Page Token da Inspire Sabor & Vida: permanente (nunca expira)
- Pra renovar o User Token: Maira abre Graph API Explorer → gera short-lived
  → extende no Access Token Tool → long-lived de 60 dias.
- A gente só precisa dele pra puxar Analytics da Fanpage no relatório diário.

### Token SendWebPush
- Não expira (permanente até ser regenerado manualmente).
- Dashboard: https://sendwebpush.com/dashboard/api
- Secret: SENDWEBPUSH_TOKEN
- Usado pelo workflow push-diario.yml pra criar 1 campanha push/dia agendada.

### Tokens expostos no chat
Toda vez que um token passou pelo chat em texto plano, considera comprometido:
- Regenerar Page Token depois de implementar: Business Settings → Páginas
  → Inspire Sabor & Vida → Anular tokens de página → gerar novo.
- O User Token invalida ao regenerar no Explorer.
- Regenerar token SendWebPush em dashboard/api → "Gerar novo token".

---

## ✅ Implementado em 03/12/2026

### Push Notification diário (SendWebPush)
Workflow push-diario.yml roda 02:07 BV todo dia e cria campanha push
agendada pras 08:00 LOCAL de cada inscrito (local_time=True via API).
Com esse flag, lead no BR recebe 08:00 BV, lead em PT recebe 08:00 PT,
etc. Expectativa de CTR ~15-20% (comparável à Receita Leite de Pássaro
que fez 19.23%).

Nomes dos campos descobertos inspecionando HTML da interface web com
DevTools (doc oficial da SendWebPush lista só 5 obrigatórios):
- date_schedule → agendamento
- local_time → horário local de cada inscrito
- button_text → texto do botão opcional
- is_recurring → recorrente
- ttl_seconds → TTL offline

### Formato link preview no canal Telegram público
Trocou sendPhoto por sendMessage com link_preview_options.url, gerando
preview card clicável (clique na imagem = direto no blog = AdSense).
Mantém botão inline "VER RECEITA COMPLETA". Corpo da mensagem tem só:
- CTA "Clique na imagem acima pra ver a receita completa 👆" (6 variações)
- BÔNUS "Veja mais receitas de [CATEGORIA SORTEADA] 👇" (6 variações x
  30 categorias) → link de pesquisa ?s=X do WordPress (mais pageviews)
- Hashtags
