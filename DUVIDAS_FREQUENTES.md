# Dúvidas Frequentes oficiais do Mirror — rascunho para revisão

Status: rascunho de 09/12/2026, ainda não publicado.

Depois de aprovadas, estas dúvidas aparecem para os clientes na aba Dúvidas da Área Educacional e viram a base da
IA do WhatsApp (`/integrations/funnel/knowledge`). A IA responde a partir delas e indica a aula ao lado de cada uma.

Fontes: as falas do corte final das 17 aulas (`Videos/Trademetric/_CLAUDE/Aulas/*/fala_seq.txt`) e o código do Mirror.
Nenhuma resposta cita retorno, capital mínimo ou preço, porque esses números mudam e ficam na página de cada
portfólio.

---

## Copy trade e o Mirror

**1. O que é copy trade?**
Você conecta a sua conta numa corretora a um trader por meio de uma plataforma, e as operações dele são repetidas
na sua conta. Se ele compra, você compra; se ele tem prejuízo, você também tem.
Aula: *Copytrade + O que é o Mirror*

**2. O que é o Trademetric Mirror?**
É a tecnologia que conecta a sua conta MetaTrader 5 às estratégias dos portfólios e replica as ordens na sua
corretora. Criar a conta é grátis: você assiste às aulas, compara os portfólios e simula com o seu capital. Só paga
quem decide copiar um portfólio.
Aula: *Copytrade + O que é o Mirror*

**3. Do que eu preciso para começar?**
De uma conta numa corretora com a plataforma MetaTrader 5 e saldo nela. Abrir conta em corretora costuma ser
grátis. Depois de assinar um portfólio, você informa o número da conta e escolhe como copiar.
Aulas: *Qual o papel da corretora* e *Do zero ao copy*

**4. Quais corretoras funcionam?**
Para os portfólios da B3, as mais usadas pelos clientes são XP, Clear, Rico e Genial. Outras corretoras com
MetaTrader 5 também podem funcionar: informe a sua no cadastro ou pergunte antes de assinar.
Aula: *Qual o papel da corretora*
> ⚠️ Conferir: a lista e se a conta precisa ser do tipo hedging (o PLANO_MVP diz que as contas são hedging,
> inclusive na B3).

**5. Quanto dinheiro eu preciso para começar?**
Não há um valor único. Cada portfólio mostra o seu capital mínimo recomendado: abra o cartão do portfólio e ele
aparece junto com o valor da assinatura. O capital fica na sua corretora, não na Trademetric.
Aula: *Quanto dinheiro para começar*

## O seu dinheiro e a segurança

**6. A Trademetric ou o trader têm acesso ao meu dinheiro?**
Não. O dinheiro fica na sua corretora, em seu nome. O trader só faz as operações dele e nem sabe quanto você tem.
A Trademetric só envia as ordens para a sua conta. Depósitos, saques e transferências continuam só com você.
Aulas: *Alguém tem acesso ao meu dinheiro* e *O Trademetric Mirror tem acesso ao meu dinheiro*

**7. E a corretora, pode mexer no meu dinheiro?**
A corretora guarda o seu dinheiro e os seus ativos (custódia) e executa as ordens em seu nome. Ela não pode
transferir nem sacar sem a sua ordem: o mercado é regulado. Os saques você pede pelo app da corretora ou pelo seu
assessor.
Aulas: *Custódia e execução de ordens* e *Qual o papel da corretora*

**8. Que senha eu passo para o Mirror?**
A senha de negociação do MetaTrader 5, que a corretora envia por e-mail junto com o número da conta e o servidor.
Ela só permite executar ordens, nunca transferências. A senha do app da corretora, do PIX e do banco são outras,
e a Trademetric nunca pede essas.
Aula: *Senha de negociação*
> ⚠️ Conferir: é a senha principal (master) do MT5, não a de investidor? A aula *Do zero ao copy* a chama de "senha
> de acesso do MetaTrader 5".

**9. Posso trocar a senha ou cortar o acesso?**
Sim, quando quiser. Se trocar a senha de negociação na corretora, a cópia para até você informar a nova no Mirror.
Ao cancelar, o Mirror deixa de enviar ordens para a sua conta.
Aulas: *Senha de negociação* e *O Trademetric Mirror tem acesso ao meu dinheiro*

## Riscos e responsabilidades

**10. Posso perder dinheiro?**
Sim. O copy trade repete as operações do trader, e elas podem dar prejuízo, às vezes grande. Toda estratégia tem
sequências de perdas que podem durar dias, semanas ou meses. Resultados passados não garantem resultados futuros.
Aula: *Os riscos do trade*

**11. O que é a "maior queda" (drawdown)?**
É quanto o resultado caiu desde o ponto mais alto. Todo trader tem. Ela aparece no cartão de cada portfólio: olhe
antes de assinar e comece com um valor que você aceita ver oscilar.
Aula: *Os riscos do trade*

**12. Quem responde por cada coisa?**
O resultado das operações é do trader e de você, que escolheu copiar. A corretora executa as ordens. Se uma ordem
do trader não chegou à sua conta por falha da cópia, isso é com o Mirror, que faz a réplica.
Aula: *Responsabilidades no Copytrade*

## Custos e assinatura

**13. Quanto custa?**
Criar a conta é grátis. Para copiar, você paga a assinatura do portfólio, cujo valor aparece na página dele. Se
escolher a execução na nuvem, ela é cobrada junto. Fora isso, há os custos da bolsa (emolumentos e taxas de registro)
e, em algumas corretoras, a corretagem: são centavos por operação, mas somam no mês.
Aula: *Os custos do copy trade*

**14. Como escolho o tamanho da cópia?**
No checkout você escolhe quantas unidades do portfólio quer copiar: com 2 unidades, a sua conta opera o dobro dos
contratos do portfólio, e a assinatura é o preço de uma unidade vezes a quantidade. Para começar, 1 unidade costuma
bastar. Dá para aumentar depois em Minhas assinaturas.
Aula: *Lotes e Contratos*
> ⚠️ Conferir: o texto antigo da página "Como funciona" ainda fala em "plano" e "menor plano"; vale atualizar também.

**15. Como pago?**
Pelo cartão de crédito, no checkout do Mirror, processado pela Stripe. A Trademetric não vê nem guarda os dados do
seu cartão. A assinatura renova sozinha a cada período.
Aula: *Do zero ao copy*

**16. Como cancelo?**
Em Minhas assinaturas, quando quiser. A assinatura vale até o fim do período pago e não renova mais. Para parar de
copiar na hora, use a chave de pausa no painel.

## Usando o Mirror

**17. Como assino e conecto a minha conta?**
Em Portfólios, escolha um, veja o resultado e simule com o seu capital. Siga o checkout, aceite o aviso de risco e
pague. Depois, informe o número da conta MT5, o servidor da corretora e a senha de negociação. A cópia começa na
próxima operação do portfólio.
Aula: *Do zero ao copy*

**18. Preciso deixar o computador ligado?**
Só se escolher copiar pelo seu computador: o MetaTrader precisa ficar aberto e conectado durante todo o pregão. Com
a execução na nuvem, o MetaTrader roda num servidor da Trademetric, ligado o tempo todo, e você não precisa de
computador ligado nem se preocupar com internet ou queda de energia.
Aula: *Do zero ao copy*

**19. Posso testar com conta demo?**
Sim, a cópia funciona com uma conta de simulação (demo) do MetaTrader 5.
Aula: *Do zero ao copy*
> ⚠️ Conferir: vale para todos os portfólios e corretoras?

**20. Day trade ou swing trade: o que os portfólios fazem?**
Day trade compra e vende no mesmo dia e termina o pregão sem posição; swing trade fica posicionado por dois dias ou
mais, e por isso fica exposto a notícias fora do horário da bolsa. A página de cada portfólio mostra como ele opera.
Aulas: *O que é Daytrade e Swing Trade* e *Diferenças entre DT e ST*

---

## Ficou de fora de propósito

Itens das aulas que eu não levei para as dúvidas:

- **"No Brasil só é permitida a mensalidade"** (aula *Por que o trader vende copy*): é uma afirmação jurídica. Vale
  passar por quem cuida da parte da CVM antes de ir para as dúvidas.
- **"Copiar as melhores operações" e "você compartilha do lucro"** (aula *Copytrade + O que é o Mirror*): têm tom
  promocional.
- **Números de exemplo** (retorno de 1,5% em 90 dias, capital de R$ 2.000, R$ 5.000 e R$ 9.000, simulação de R$ 844
  ou R$ 964): mudam com o tempo. Na aula *Do zero ao copy*, além disso, os dois valores da simulação não batem.
- **"Trade Manager"** na aula *Do zero ao copy*: provavelmente queria dizer Trademetric Mirror.
- **"Pelo nosso aplicativo"** na aula *O Trademetric Mirror tem acesso…*: hoje o Mirror é só pelo site.
- **A aula *O que é trading*** não tem `fala_seq.txt`. Usei a sequência de palavras do corte, que só serviu de
  contexto.

## Para aprovar

1. Corrija ou corte o que quiser direto neste arquivo, sobretudo os itens com ⚠️.
2. Me avise, e eu publico as dúvidas como oficiais no Mirror, cada uma com o link da aula.
