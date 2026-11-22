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

TERMOS_INTERACAO: tuple[str, ...] = (
    "EU",
    "OI",
    "SIM",
    "QUERO",
    "ACEITO",
    "ADORO",
    "AMO",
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

# Link do canal Telegram — usado como variação anti-spam em ~20% dos
# primeiros comentários dos posts da Fanpage. Substitui a antiga landing
# /dicas-receitasvip/ (que direcionava pro grupo WhatsApp) porque a
# estratégia virou concentrar tudo no canal Telegram Laura Schmidt.
URL_LEAD_MAGNET = "https://t.me/lauraschmidtreceitas"

# Base do site pra montar URLs de busca (?s=termo).
URL_BASE_BUSCA = "https://dicasessenciais.net/?s={termo}"
