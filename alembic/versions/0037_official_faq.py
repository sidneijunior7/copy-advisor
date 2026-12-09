"""The official FAQ (DUVIDAS_FREQUENTES.md, approved 09/12/2026): shown to every client in the Education area and
read by the WhatsApp attendant (funnel.knowledge). Only questions not there yet are added.

Revision ID: 0037_official_faq
Revises: 0036_signup_origin
Create Date: 2026-12-09
"""
import datetime

from alembic import op
import sqlalchemy as sa

revision = "0037_official_faq"
down_revision = "0036_signup_origin"
branch_labels = None
depends_on = None

FAQS = [
    ('O que é copy trade?',
     'Você conecta a sua conta numa corretora a um trader por meio de uma plataforma, e as operações dele são repetidas na sua conta. Se ele compra, você compra; se ele tem prejuízo, você também tem.\n\nVeja a aula: Copytrade + O que é o Mirror.'),
    ('O que é o Trademetric Mirror?',
     'É a tecnologia que conecta a sua conta MetaTrader 5 às estratégias dos portfólios e replica as ordens na sua corretora. Criar a conta é grátis: você assiste às aulas, compara os portfólios e simula com o seu capital. Só paga quem decide copiar um portfólio.\n\nVeja a aula: Copytrade + O que é o Mirror.'),
    ('Do que eu preciso para começar?',
     'De uma conta numa corretora com a plataforma MetaTrader 5 e saldo nela. Abrir conta em corretora costuma ser grátis. Depois de assinar um portfólio, você informa o número da conta e escolhe como copiar.\n\nVeja as aulas: Qual o papel da corretora e Do zero ao copy.'),
    ('Quais corretoras funcionam?',
     'Para os portfólios da B3: XP, Clear, Rico e Genial, com MetaTrader 5. A conta MT5 precisa ser do tipo hedging: se não souber qual é a sua, pergunte à corretora ou ao seu assessor.\n\nVeja a aula: Qual o papel da corretora.'),
    ('Quanto dinheiro eu preciso para começar?',
     'Não há um valor único. Cada portfólio mostra o seu capital mínimo recomendado: abra o cartão do portfólio e ele aparece junto com o valor da assinatura. O capital fica na sua corretora, não na Trademetric.\n\nVeja a aula: Quanto dinheiro para começar.'),
    ('A Trademetric ou o trader têm acesso ao meu dinheiro?',
     'Não. O dinheiro fica na sua corretora, em seu nome. O trader só faz as operações dele e nem sabe quanto você tem. A Trademetric só envia as ordens para a sua conta. Depósitos, saques e transferências continuam só com você.\n\nVeja as aulas: Alguém tem acesso ao meu dinheiro e O Trademetric Mirror tem acesso ao meu dinheiro.'),
    ('E a corretora, pode mexer no meu dinheiro?',
     'A corretora guarda o seu dinheiro e os seus ativos (custódia) e executa as ordens em seu nome. Ela não pode transferir nem sacar sem a sua ordem: o mercado é regulado. Os saques você pede pelo app da corretora ou pelo seu assessor.\n\nVeja as aulas: Custódia e execução de ordens e Qual o papel da corretora.'),
    ('Que senha eu passo para o Mirror?',
     'A senha principal (master) da sua conta MetaTrader 5, que a corretora envia por e-mail junto com o número da conta e o servidor. Ela é só do ambiente de negociação: permite executar ordens, nunca transferências. A senha do app da corretora, do PIX e do banco são outras, e a Trademetric nunca pede essas.\n\nVeja a aula: Senha de negociação.'),
    ('Posso trocar a senha ou cortar o acesso?',
     'Sim, quando quiser. Se trocar a senha de negociação na corretora, a cópia para até você informar a nova no Mirror. Ao cancelar, o Mirror deixa de enviar ordens para a sua conta.\n\nVeja as aulas: Senha de negociação e O Trademetric Mirror tem acesso ao meu dinheiro.'),
    ('Posso perder dinheiro?',
     'Sim. O copy trade repete as operações do trader, e elas podem dar prejuízo, às vezes grande. Toda estratégia tem sequências de perdas que podem durar dias, semanas ou meses. Resultados passados não garantem resultados futuros.\n\nVeja a aula: Os riscos do trade.'),
    ('O que é a "maior queda" (drawdown)?',
     'É quanto o resultado caiu desde o ponto mais alto. Todo trader tem. Ela aparece no cartão de cada portfólio: olhe antes de assinar e comece com um valor que você aceita ver oscilar.\n\nVeja a aula: Os riscos do trade.'),
    ('Quem responde por cada coisa?',
     'O resultado das operações é do trader e de você, que escolheu copiar. A corretora executa as ordens. Se uma ordem do trader não chegou à sua conta por falha da cópia, isso é com o Mirror, que faz a réplica.\n\nVeja a aula: Responsabilidades no Copytrade.'),
    ('Quanto custa?',
     'Criar a conta é grátis. Para copiar, você paga a assinatura do portfólio, cujo valor aparece na página dele. Se escolher a execução na nuvem, ela é cobrada junto. Fora isso, há os custos da bolsa (emolumentos e taxas de registro) e, em algumas corretoras, a corretagem: são centavos por operação, mas somam no mês.\n\nVeja a aula: Os custos do copy trade.'),
    ('Como escolho o tamanho da cópia?',
     'No checkout você escolhe quantas unidades do portfólio quer copiar: com 2 unidades, a sua conta opera o dobro dos contratos do portfólio, e a assinatura é o preço de uma unidade vezes a quantidade. Para começar, 1 unidade costuma bastar. Dá para aumentar depois em Minhas assinaturas.\n\nVeja a aula: Lotes e Contratos.'),
    ('Como pago?',
     'Pelo cartão de crédito, no checkout do Mirror, processado pela Stripe. A Trademetric não vê nem guarda os dados do seu cartão. A assinatura renova sozinha a cada período.\n\nVeja a aula: Do zero ao copy.'),
    ('Como cancelo?',
     'Em Minhas assinaturas, quando quiser. A assinatura vale até o fim do período pago e não renova mais. Para parar de copiar na hora, use a chave de pausa no painel.'),
    ('Como assino e conecto a minha conta?',
     'Em Portfólios, escolha um, veja o resultado e simule com o seu capital. Siga o checkout, aceite o aviso de risco e pague. Depois, informe o número da conta MT5, o servidor da corretora e a senha de negociação. A cópia começa na próxima operação do portfólio.\n\nVeja a aula: Do zero ao copy.'),
    ('Preciso deixar o computador ligado?',
     'Só se escolher copiar pelo seu computador: o MetaTrader precisa ficar aberto e conectado durante todo o pregão. Com a execução na nuvem, o MetaTrader roda num servidor da Trademetric, ligado o tempo todo, e você não precisa de computador ligado nem se preocupar com internet ou queda de energia.\n\nVeja a aula: Do zero ao copy.'),
    ('Posso usar numa conta demo?',
     'Sim. Qualquer portfólio assinado pode ser copiado numa conta de simulação (demo) do MetaTrader 5, para você acompanhar antes de usar dinheiro de verdade.\n\nVeja a aula: Do zero ao copy.'),
    ('Day trade ou swing trade: o que os portfólios fazem?',
     'Day trade compra e vende no mesmo dia e termina o pregão sem posição; swing trade fica posicionado por dois dias ou mais, e por isso fica exposto a notícias fora do horário da bolsa. A página de cada portfólio mostra como ele opera.\n\nVeja as aulas: O que é Daytrade e Swing Trade e Diferenças entre DT e ST.'),
]

faqs = sa.table("edu_faqs", sa.column("id", sa.Integer), sa.column("manager_id", sa.Integer),
                sa.column("question", sa.String), sa.column("answer", sa.Text), sa.column("audience", sa.String),
                sa.column("published", sa.Boolean), sa.column("position", sa.Integer),
                sa.column("created_at", sa.DateTime), sa.column("updated_at", sa.DateTime))


def upgrade():
    bind = op.get_bind()
    have = {r[0] for r in bind.execute(sa.select(faqs.c.question).where(faqs.c.manager_id.is_(None)))}
    start = bind.execute(sa.select(sa.func.coalesce(sa.func.max(faqs.c.position), -1))
                         .where(faqs.c.manager_id.is_(None))).scalar() + 1
    now = datetime.datetime.utcnow()
    rows = [{"manager_id": None, "question": q, "answer": a, "audience": "everyone", "published": True,
             "position": start + i, "created_at": now, "updated_at": now}
            for i, (q, a) in enumerate(f for f in FAQS if f[0] not in have)]
    if rows:
        op.bulk_insert(faqs, rows)


def downgrade():
    op.execute(faqs.delete().where(faqs.c.manager_id.is_(None), faqs.c.question.in_([q for q, _ in FAQS])))
