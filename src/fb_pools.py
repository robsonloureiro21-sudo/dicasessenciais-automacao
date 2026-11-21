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

# Captions fixas (usadas em metade dos posts; na outra metade, usa o nome
# da receita extraído do slug).
CAPTIONS_FIXAS: tuple[str, ...] = (
    "Anote essa receita",
    "Anote essa receita",  # repetida pra aumentar peso desse clássico
    "Receita pra você testar",
    "Olha essa receita",
    "Receita boa demais",
    "Essa receita é top",
    "Receita que você vai amar",
    "Prepare essa receita",
    "Receita da Laura",
    "Receita de sucesso",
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

# Página de captura de lead (grupo WhatsApp etc.) usada como link
# alternativo em ~20% dos posts, pra variar anti-spam.
URL_LEAD_MAGNET = "https://dicasessenciais.net/dicas-receitasvip/"

# Base do site pra montar URLs de busca (?s=termo).
URL_BASE_BUSCA = "https://dicasessenciais.net/?s={termo}"
