"""Catálogo de mensagens de bom-dia da Laura Schmidt.

A ideia é soar pessoal, criar vínculo com o público e não repetir.
Rotaciona pela data: a mesma mensagem só volta depois de N dias.
"""
from __future__ import annotations

from datetime import date

MENSAGENS: tuple[str, ...] = (
    "☀️ Bom dia, meus queridos! Que esse dia seja cheio de coisa boa — na vida e no prato. Qual receita vai preparar hoje?",
    "☕ Bom dia! Já tô na cozinha, planejando as receitas pra hoje. Prepara a xícara aí que logo chega a primeira!",
    "🌻 Bom dia, gente linda! Hoje é dia de cozinhar com carinho. Deixa eu te ajudar a decidir o cardápio? 😉",
    "☀️ Bom dia! Se cozinhar é um ato de amor, quem vocês estão amando hoje? Me conta aí nos comentários! ❤️",
    "🥐 Bom dia! Começar o dia com uma receita boa é meio caminho andado. Bora juntos?",
    "☀️ Bom dia! Hoje a inspiração tá em alta — acordei com cheirinho de café e ideia de receita boa pra compartilhar.",
    "🌞 Bom dia! Um dia de cada vez, uma receita de cada vez. Qual vai ser a sua hoje?",
    "☕ Bom dia! Acabei de passar o café e já venho correndo com a primeira receita. Fica aí comigo!",
    "🌼 Bom dia! A cozinha é meu lugar favorito pra pensar. Hoje pensei em vocês e já separei umas receitas boas.",
    "☀️ Bom dia, pessoal! Hora de encher a casa de cheiro gostoso. Bora cozinhar junto?",
    "🍞 Bom dia! Nada melhor que começar o dia com um café quentinho e uma receita nova pra testar.",
    "🌅 Bom dia! Hoje vou mandar sugestões pra café, almoço, lanche e jantar — todo o roteiro. Fica ligado!",
    "💛 Bom dia, meus amores! Que esse dia traga tudo de bom — e muita comida gostosa, claro.",
    "🌻 Bom dia! Cozinhar é terapia, e eu preparei umas receitas pra adoçar seu dia.",
    "☀️ Bom dia! Levanta, estica, bebe uma água e vem comigo pra cozinha. Receitinha boa já vem!",
)


def mensagem_do_dia(hoje: date | None = None) -> str:
    """Devolve a mensagem de bom-dia pro dia, rotacionando pelo catálogo."""
    d = hoje or date.today()
    indice = d.toordinal() % len(MENSAGENS)
    return MENSAGENS[indice]


if __name__ == "__main__":
    print(mensagem_do_dia())
