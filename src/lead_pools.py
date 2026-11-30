"""Pools de mensagens para os pipelines de lead capture.

Baseado nos fluxos reais do ManyChat antigo do Robson:
- Comment Reply: Private Reply quando alguém comenta em QUALQUER post da Fanpage
- DM Auto-Reply: resposta quando alguém manda DM pra Fanpage com keyword

Ambos enviam Button Template com link pra /dicas-receitasvip/ (landing
page de captura que leva pro grupo do WhatsApp).
"""

# Template base (ManyChat original):
#   "Oi, [Primeiro Nome]! Vi que vc comentou em nossa publicação!
#    Diga SIM e toque aqui 👇👇👇"
#   [Botão: Sim] → /dicas-receitasvip/

# Pool de mensagens pra Comment Reply (Private Reply em comentário).
# {nome} será substituído pelo primeiro nome do usuário, ou cai no fallback
# "amiga" quando o nome não for obtido.
COMMENT_REPLY_MENSAGENS: tuple[str, ...] = (
    "Oi {nome}, vi que vc comentou! Receitas novas todo dia direto no seu celular, entra aqui 👇👇👇",
    "Oiê {nome}! Vi seu comentário. Pega a receita e muitas outras aqui 👇",
    "Oi {nome}, que bom que gostou! Entra no meu canal pra receber receitas novas todo dia 👇",
    "Olá {nome}! Vi seu comentário. Quer receber receitas direto no celular? Toca aqui 👇👇",
    "Oi {nome}! A receita tá aqui, entra no canal pra ver essa e muitas outras 👇👇👇",
    "{nome}, vi que vc quer a receita! Entra no canal que posto várias por dia 👇",
    "Oiê {nome}, aqui tá a receita e muito mais pra vc 👇👇👇",
    "Oi {nome}! Receitas novas todo dia aqui, entra pra ver 😊 👇",
    "{nome}, pega aqui essa e várias outras receitas 👇👇👇",
    "Oi {nome}! Clica no botão e entra no canal de receitas 👇",
)

# Pool de mensagens pra DM Auto-Reply.
# Formato parecido, mas texto de abertura diferente (a pessoa veio na DM
# direto, não comentando — então "vi que vc comentou" não faz sentido).
DM_REPLY_MENSAGENS: tuple[str, ...] = (
    "Oi {nome}! A receita está no meu canal, entra aqui 👇👇👇",
    "Oiê {nome}! Pega a receita e muitas outras aqui 👇",
    "Oi {nome}! Clica aqui pra entrar no canal de receitas 👇👇👇",
    "{nome}, receitas novas todo dia aqui embaixo 👇",
    "Oi {nome}! Toca abaixo pra receber receitas no seu celular 👇👇👇",
    "Oiê {nome}! Canal com receita todo dia, entra aí 😊 👇",
    "Oi {nome}! A receita tá aqui no canal, aproveita 👇👇👇",
    "{nome}, pega aqui essa e várias outras receitas 👇",
    "Oi {nome}! Toca abaixo e já começa a receber receitas 👇👇👇",
    "Olá {nome}! Canal com várias receitas aqui 👇",
)

# Nome de fallback quando a Graph API não devolve first_name (usuário
# com perfil restrito, bot sem permissão, etc.).
FALLBACK_NOME = "amiga"

# Keywords que ativam o DM Auto-Reply (lower case, compara case-insensitive
# com a mensagem inteira; qualquer ocorrência basta). Mesma lista do fluxo
# ManyChat original.
KEYWORDS_DM: tuple[str, ...] = (
    "comecar", "começar",
    "quero",
    "receita",
    "oi", "olá", "ola",
    "eu",
    "cade", "cadê",
    "up",
    "link",
    "sim",
    "aceito",
    "adoro",
    "amo",
)

# Botões possíveis (variação anti-spam).
BOTAO_TEXTOS: tuple[str, ...] = (
    "Sim",
    "SIM",
    "Entrar no canal",
    "Entrar no Telegram",
    "Ver no Telegram",
    "Quero receber",
    "Receita aqui",
)

# URL destino do botão. A landing page tem um painel PHP próprio do
# Robson que:
#   1. Conta visitas (analytics por dia)
#   2. Redireciona pro canal/grupo ATUAL (hoje é Telegram Laura Schmidt)
#   3. Rotaciona entre múltiplos destinos quando bate um threshold
#      ("Intervalo de Mudança de Grupo")
# Mandar os leads por aqui preserva as métricas e deixa o Robson mudar
# o destino final sem mexer no código.
URL_LANDING = "https://dicasessenciais.net/dicas-receitasvip/"

# Respostas PÚBLICAS no comentário DIRECIONANDO a pessoa pra mandar DM.
# Usado desde 30/11/2026, após o Facebook restringir Private Reply API —
# em vez do bot mandar DM direto, a pessoa é convidada a mandar DM voluntária
# e o Pipeline B (DM Auto-Reply) responde com Button Template.
COMMENT_PUBLIC_DIRECIONAMENTO_DM: tuple[str, ...] = (
    "Oi {nome}! 💕 Me manda um OI no privado que eu te envio a receita completa 👇",
    "Oiê {nome}! 🥰 Vai no privado e me manda uma mensagem — já te envio a receita!",
    "Olá {nome}! Me chama no privado com um OI que te mando a receita agora mesmo 😍",
    "Oi {nome}! 😘 Entra no privado e manda qualquer coisa que te envio a receita rapidinho!",
    "Oiê {nome}! Me chama no direct com um OI que eu respondo com a receita 💌",
    "{nome}, me manda um OI no privado que eu te envio a receita completinha! 🤗",
    "Oi {nome}! 💖 Dá uma passada no privado e manda OI — te mando a receita direto!",
    "Oiê {nome}! Me manda uma mensagem no privado que eu te envio a receita 🥳",
    "Olá, {nome}! Manda OI no privado que eu já te mando a receita completa 💛",
    "Oi {nome}! 😊 Vem no privado e me manda qualquer mensagem — respondo com a receita!",
    "Oi {nome}! Chama a gente no privado com um OI que te mandamos a receita na hora 🌟",
    "Olá {nome}! 💐 Me escreve no privado e eu te envio a receita rapidinho!",
    "Oiê {nome}! Manda OI pra gente no privado que te enviamos a receita 💕",
    "Oi {nome}! 🥰 Me chama no inbox que te mando a receita agora!",
    "Olá, {nome}! Entra no privado e manda uma mensagem — te enviamos a receita 💌",
)

# (Legado) Respostas PÚBLICAS no comentário avisando que a DM foi enviada.
# Era usado quando Private Reply funcionava: bot mandava DM primeiro e
# depois respondia publicamente avisando. Mantido pra referência histórica.
COMMENT_PUBLIC_REPLIES: tuple[str, ...] = (
    "Obrigada, {nome}! Acabei de te chamar no privado. 🤗",
    "Obrigada, {nome}! Mandei mensagem no seu privado. 💖",
    "Valeu, {nome}! Te enviei uma DM agora. 😉",
    "Obrigada, {nome}! Confere sua inbox privada. ✨",
    "Obrigada, {nome}! Te escrevi no direct. 💬",
    "Obrigada, {nome}! Chegou uma mensagem minha no privado. 📬",
    "OBRIGADA, {nome}! Olha o privado aí. 😍",
    "Obrigada, {nome}! Já te chamei no direct. 😘",
    "Obrigada, {nome}! Te mandei um alô no privado. 👋",
    "Obrigada, {nome}! Acabei de mandar uma msg no seu privado. 💖",
    "Obrigada, {nome}! Dá uma olhada no direct. 👀",
    "Obrigada, {nome}! Te enviei uma mensagem por DM. 💌",
    "Obrigada, {nome}! Falei contigo no privado agora. 💫",
    "Obrigada, {nome}! Te chamei no inbox. 😊",
    "Obrigada, {nome}! Mensagem no privado enviada! ✅",
    "Obrigada, {nome}! Te mandei um recadinho no direct. 🥰",
    "Obrigada, {nome}! Confere o privado, por favor. 🙏",
    "Obrigada, {nome}! Tem novidade tua no inbox. 📩",
    "Obrigada, {nome}! Respondi no seu privado. 💌",
    "Obrigada, {nome}! Já segui mensagem no direct. ✨",
)
