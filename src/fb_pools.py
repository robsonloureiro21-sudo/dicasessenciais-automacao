"""Pools de textos pra Facebook Page (baseados no padrão real que o Robson
validou manualmente antes da automação).

Captions curtos: SEMPRE seguidos de "Ingredient...Ver mais" na linha de
baixo (adicionado em facebook_page_poster.py). Duas estratégias:
- Fixo: "Anote essa receita"
- Nome curto da receita extraído do slug (3-5 palavras)

CTAs do primeiro comentário: gerados combinando 3 listas pra maximizar
variação e dificultar detecção de padrão pelo Meta.
Combinações possíveis: 5 x 4 x 3 = 60 variações únicas.
"""

# Captions fixas (usadas em ~metade dos posts; na outra metade, usa o nome
# da receita extraído do slug). Baseadas nos exemplos reais do Robson.
CAPTIONS_FIXAS: tuple[str, ...] = (
    # Clássicos imperativos
    "Anote essa receita",
    "Anote essa receita",  # peso extra pra esse clássico
    "Anote essa receita maravilhosa",
    "Anote essa receita que é sucesso",
    "Olha essa receita",
    # Personais/humanos — os que mais engajam
    "Fiz e não sobrou nada dessa delícia",
    "Quando eu faço não sobra nada",
    "Quando eu faço nao sobra nada",  # variação sem acento (humano)
    "Fiz e me surpreendi",
    "Fiz essa receita e amei",
    "Testei essa receita e ficou top",
    "Fiz hoje e já virou favorita",
    "Fiz e aprovei",
    "Essa receita conquistou minha família",
    # Convites suaves
    "Receita pra você testar",
    "Prepare essa receita",
    "Receita que você vai amar",
)

# Componentes do CTA de comentário. Gerado em runtime combinando um de cada.
VERBOS_ACAO: tuple[str, ...] = (
    "Diga",
    "Comente",
    "Mande",
    "Digite",
    "Fale",
    "Escreva",
    "Manda",
    "Fala",
)

# Termos que o bot pede pros seguidores comentarem.
# IMPORTANTE: precisa casar EXATAMENTE com as palavras-chave do Comment
# Auto-Reply configurado no Meta Business Suite da Inspire Sabor & Vida.
# Quando o seguidor comenta uma dessas palavras, a automação nativa do
# Meta dispara DM privada automática → Meta Business Agent assume
# conversa → entrega blog + Telegram seguindo a estratégia 60/40.
# Última sincronia: 01/12/2026
TERMOS_INTERACAO: tuple[str, ...] = (
    "ACEITO",
    "QUERO",
    "RECEITA",
    "SIM",
    "OI",
    "EU",
    "AMEI",
    "DELICIA",
    "OK",
    "UP",
)

VERBOS_RESULTADO: tuple[str, ...] = (
    "receba",
    "veja",
    "pegue",
    "confira",
    "garanta",
)

# Termos de parada no slug — palavras que, quando encontradas, definem onde
# cortar a extração do "nome curto" pra caption. Usado em extrair_nome_curto()
# e também em termo_busca() pra decidir o termo genérico do link de busca.
PALAVRAS_CONEXAO: frozenset[str] = frozenset({
    "de", "da", "do", "das", "dos",
    "com", "sem", "na", "no", "nas", "nos",
    "ao", "a", "o", "e",
    "para", "pra",
    "em", "ou",
})

# Landing page do painel do Robson (`/dicas-receitasvip/`). Hoje
# redireciona pro canal Telegram Laura Schmidt, mas o painel permite
# trocar destino/rotacionar grupos sem mexer no código.
URL_LEAD_MAGNET = "https://dicasessenciais.net/dicas-receitasvip/"

# Base do site pra montar URLs de busca (?s=termo).
URL_BASE_BUSCA = "https://dicasessenciais.net/?s={termo}"
