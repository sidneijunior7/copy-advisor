import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { PRIVACY_PATH, TERMS_PATH } from '../components/TermsNotice';
import { COOKIES_PATH } from '../components/CookieBanner';
import { MARKETING_OFFERED, openCookiePreferences } from '../lib/consent';
import { COMPANY, LEGAL_DATE, LEGAL_VERSION } from '../lib/company';

// The Terms of Use and the Privacy Policy, for the Mirror as a platform: Trademetric supplies the technology, and
// each trader sells the copy of its own portfolios. The policy says what privacy.py (API) does with each kind of
// data and for how long: change one, change the other, and bump LEGAL_VERSION so that who signs up next accepts
// the new text. Nothing here may say more than the product does: a rule for traders is written as their duty, not
// as a check the platform runs, until the platform runs it

const link = 'font-medium text-primary underline-offset-4 hover:underline';
const Mail = () => <a href={`mailto:${COMPANY.email}`} className={link}>{COMPANY.email}</a>;

function LegalDoc({ title, children }: { title: string; children: ReactNode }) {
    return (
        <article className="mx-auto max-w-3xl space-y-8">
            <header className="space-y-1">
                <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
                <p className="text-sm text-muted-foreground">Versão {LEGAL_VERSION}, de {LEGAL_DATE}.</p>
            </header>
            {children}
        </article>
    );
}

function Section({ n, title, children }: { n: number; title: string; children: ReactNode }) {
    return (
        <section className="space-y-3">
            <h2 className="text-lg font-semibold">{n}. {title}</h2>
            <div className="space-y-3 text-sm leading-relaxed text-muted-foreground [&_strong]:font-medium [&_strong]:text-foreground">
                {children}
            </div>
        </section>
    );
}

function List({ children }: { children: ReactNode }) {
    return <ul className="list-disc space-y-1.5 pl-5">{children}</ul>;
}

export function PrivacyPage() {
    return (
        <LegalDoc title="Política de Privacidade">
            <Section n={1} title="Quem somos e quem são os traders">
                <p>
                    O Trademetric Mirror é uma plataforma operada por <strong>{COMPANY.legalName}</strong>, CNPJ {COMPANY.cnpj},
                    com sede na {COMPANY.address} ("Trademetric"). A Trademetric fornece a tecnologia: a conta, o software que
                    replica as operações e a execução na nuvem.
                </p>
                <p>
                    Os portfólios são publicados e vendidos por <strong>traders</strong> independentes, identificados na página
                    de cada portfólio.
                </p>
                <List>
                    <li>A <strong>Trademetric é a controladora</strong> dos dados pessoais tratados para operar a plataforma, nos termos da Lei Geral de Proteção de Dados (Lei 13.709/2018).</li>
                    <li>O <strong>trader é controlador independente</strong> dos dados que recebe sobre quem assina os portfólios dele (seção 4), para a relação dele com você.</li>
                </List>
                <p>Para qualquer assunto sobre os seus dados, escreva para <Mail />. É o nosso canal de atendimento ao titular.</p>
            </Section>

            <Section n={2} title="Quais dados tratamos e para quê">
                <List>
                    <li><strong>Cadastro:</strong> e-mail, nome e senha. Guardamos só um código derivado da senha, não a senha. Usamos para criar a sua conta, permitir o acesso e enviar avisos sobre ela.</li>
                    <li><strong>CPF:</strong> para identificar o titular da conta e impedir mais de uma conta por pessoa, inclusive uma só Conta Simulação do Ambiente de Testes por portfólio. Não é mostrado aos traders.</li>
                    <li><strong>Ambiente de Testes:</strong> a Conta Simulação que você abre para acompanhar um portfólio com dinheiro fictício guarda o capital e as unidades que você escolheu, o seu palpite sobre a queda, os dias em que você a visitou e as conquistas. Usamos para mostrar a sua simulação e, se você permitiu, para avisar pelo WhatsApp. É apagado quando você encerra a conta.</li>
                    <li><strong>Conta de negociação:</strong> o número da sua conta MetaTrader 5, o servidor da corretora e, se você informar, a corretora e a assessoria. Usamos para liberar e configurar a cópia.</li>
                    <li><strong>Senha de negociação da conta MetaTrader 5:</strong> só se você contratar a execução na nuvem. É guardada cifrada e usada apenas para manter o seu terminal conectado. É apagada quando você remove a hospedagem ou encerra a conta; se você apenas pausar a nuvem, ela continua guardada.</li>
                    <li><strong>Operações e saldo:</strong> cada ordem copiada na sua conta (volume, preço, resultado e eventuais erros) e o saldo e o patrimônio da conta, registrados por hora enquanto ela está conectada. Usamos para executar a cópia no tamanho que você definiu, mostrar o seu desempenho e prestar suporte.</li>
                    <li><strong>Pagamento:</strong> a assinatura de um portfólio é paga pelo checkout da plataforma, processado pela Stripe, ou pela página de pagamento do próprio trader. Não recebemos nem guardamos os dados do seu cartão. Quando o pagamento passa pelo checkout da plataforma, guardamos o identificador do pagamento e a situação da assinatura.</li>
                    <li><strong>Simulação no checkout:</strong> se você informar o e-mail antes de criar a conta, guardamos o e-mail e o plano simulado para enviar a simulação e, uma vez, um lembrete. Todo e-mail traz um link para parar de receber.</li>
                    <li><strong>Registros de aceite:</strong> a data, a versão do texto e o endereço IP de quando você aceitou os Termos de Uso e esta Política, e a data em que confirmou a ciência dos riscos.</li>
                    <li><strong>Registros de acesso:</strong> endereço IP, data e hora do cadastro, de cada login e da renovação da sessão, por segurança e por exigência legal.</li>
                    <li><strong>Área Educacional:</strong> as aulas que você marcou como concluídas.</li>
                    <li><strong>WhatsApp:</strong> o número, só se você informar. Com a sua autorização expressa, enviamos por ele orientações sobre o uso da plataforma e lembretes de uma contratação não concluída. Para parar, responda SAIR ou desmarque a opção na sua conta. Se você nos escrever pelo WhatsApp, usamos o número para encontrar a sua conta e responder sobre ela.</li>
                    <li><strong>Origem do cadastro:</strong> a campanha do link que trouxe você até o cadastro (por exemplo, o anúncio ou a conversa no WhatsApp), para sabermos quais canais funcionam. Não identifica você fora da plataforma.</li>
                    <li><strong>E-mails de orientação:</strong> depois do cadastro, enviamos alguns e-mails para ajudar você a conhecer a plataforma (como começar pelas aulas e como funcionam os portfólios), conforme o que você já fez nela. Todo e-mail traz um link para parar de receber.</li>
                </List>
                <p>Não pedimos dados sensíveis, como os de saúde, origem racial, religião ou biometria.</p>
            </Section>

            <Section n={3} title="Com que fundamento">
                <p>Tratamos os seus dados com base na LGPD (art. 7º):</p>
                <List>
                    <li>para <strong>executar o contrato</strong> de uso da plataforma e os passos anteriores a ele, pedidos por você, como o envio da simulação;</li>
                    <li>para <strong>cumprir obrigações legais e regulatórias</strong>, como a guarda dos registros de acesso;</li>
                    <li>para o <strong>exercício regular de direitos</strong>, guardando os registros de aceite e das operações;</li>
                    <li>com base no nosso <strong>legítimo interesse</strong>, na prevenção a fraudes, no suporte, no lembrete da simulação e nos e-mails de orientação, sempre com a possibilidade de você se opor;</li>
                    <li>com o seu <strong>consentimento</strong>, nas mensagens pelo WhatsApp, que você pode revogar a qualquer momento.</li>
                </List>
                <p>Usamos o consentimento apenas onde ele é pedido de forma expressa.</p>
            </Section>

            <Section n={4} title="Com quem compartilhamos">
                <List>
                    <li>
                        <strong>O trader do portfólio que você assina</strong> vê o seu nome, o seu e-mail, o número da sua conta
                        MetaTrader 5, a situação da sua licença e da conexão, e as cópias que falharam nessa conta. Não vê o seu
                        CPF, a sua senha nem o seu saldo. Ele usa esses dados para atender você e cumprir as obrigações da
                        atividade dele, e as regras da plataforma proíbem o uso para outro fim.
                    </li>
                    <li><strong>Prestadores de serviço</strong> que tratam dados em nosso nome: a Supabase, que hospeda o banco de dados em São Paulo; a Stripe, que processa os pagamentos; e serviços de hospedagem de servidores, de envio de e-mails, de automação das mensagens (hospedada por nós) e de monitoramento técnico.</li>
                    <li><strong>A Meta (WhatsApp Business)</strong>, só se você autorizar as mensagens pelo WhatsApp: o seu número, o seu primeiro nome e o texto das mensagens. Se você nos escrever pelo WhatsApp, as respostas podem ser preparadas por um assistente de inteligência artificial (OpenAI), que recebe o texto da conversa.</li>
                    {MARKETING_OFFERED && (
                        <li><strong>A Meta (Facebook e Instagram)</strong>, só se você permitir os cookies de marketing: as páginas visitadas, o cadastro e a compra, com identificadores do navegador, para medir os nossos anúncios. Não enviamos o seu nome, e-mail, telefone nem CPF. Veja a <Link to={COOKIES_PATH} className={link}>Política de Cookies</Link>.</li>
                    )}
                    <li><strong>Autoridades</strong>, como a Comissão de Valores Mobiliários, a entidade que credencia os analistas, a Autoridade Nacional de Proteção de Dados e o Poder Judiciário, quando houver obrigação legal ou ordem.</li>
                    <li><strong>Estatísticas públicas:</strong> a página de um portfólio pode mostrar como os seguidores copiaram, sempre de forma agregada e só a partir de um número mínimo de contas, sem identificar ninguém.</li>
                </List>
                <p>
                    Se você pagar pela página de pagamento do próprio trader, os dados informados lá são tratados por ele e pelo
                    serviço de pagamento que ele usa, fora desta plataforma. Não vendemos dados pessoais.
                </p>
            </Section>

            <Section n={5} title="Transferência para fora do Brasil">
                <p>
                    Alguns prestadores tratam dados fora do Brasil, em especial a Stripe, que processa os pagamentos, a Meta, nas mensagens pelo WhatsApp{MARKETING_OFFERED && ' e nos cookies de marketing que você permitir'}, e a OpenAI, no atendimento pelo WhatsApp. Essas
                    transferências se apoiam nos contratos de proteção de dados desses prestadores. Você pode pedir informações
                    sobre elas pelo canal da seção 1.
                </p>
            </Section>

            <Section n={6} title="Por quanto tempo guardamos">
                <List>
                    <li><strong>Enquanto a sua conta existir:</strong> os dados de cadastro, a conta de negociação, as operações, o saldo, os pagamentos e os registros de aceite.</li>
                    <li><strong>Quando a conta é encerrada:</strong> a senha, a senha de negociação, as aulas concluídas e as simulações são apagadas na hora. A sua identificação e os registros de aceite, de assinatura, de operações e de saldo ficam arquivados por <strong>5 anos</strong>, para cumprir obrigações e para defesa em eventual processo, e depois são eliminados.</li>
                    <li><strong>Senha de negociação:</strong> até você remover a hospedagem na nuvem.</li>
                    <li><strong>E-mail e simulação de quem não criou conta:</strong> 30 dias.</li>
                    <li><strong>Número de WhatsApp:</strong> enquanto a conta existir ou até você removê-lo na sua conta; é apagado no encerramento da conta. A autorização para mensagens termina quando você responde SAIR ou desmarca a opção.</li>
                    <li><strong>Registros de acesso:</strong> 6 meses.</li>
                </List>
                <p>O que o trader guarda por conta própria segue os prazos e as obrigações dele.</p>
            </Section>

            <Section n={7} title="Seus direitos">
                <p>
                    Você pode, a qualquer momento e sem custo: confirmar se tratamos os seus dados e acessá-los; corrigir dados
                    incompletos ou desatualizados; pedir a anonimização, o bloqueio ou a eliminação do que for desnecessário ou
                    excessivo; pedir a portabilidade; saber com quem compartilhamos; se opor a um tratamento; e revogar um
                    consentimento.
                </p>
                <List>
                    <li>Na página <strong>Minhas assinaturas</strong> da sua conta, você baixa uma cópia dos seus dados, pede o encerramento da conta e escolhe se quer receber mensagens pelo WhatsApp e os e-mails de orientação.</li>
                    <li>Para os demais pedidos, escreva para <Mail />.</li>
                    <li>Um pedido sobre os dados que estão com um trader pode ser feito a ele ou a nós, que encaminhamos.</li>
                </List>
                <p>
                    Respondemos em até 15 dias. Alguns dados não podem ser apagados enquanto durar uma obrigação legal de guarda.
                    Você também pode reclamar à Autoridade Nacional de Proteção de Dados (ANPD).
                </p>
            </Section>

            <Section n={8} title="Como protegemos">
                <p>
                    A conexão com a plataforma é cifrada. A senha de acesso é guardada de forma que não pode ser lida, e a senha
                    de negociação é cifrada com uma chave mantida fora do banco de dados. O acesso interno é restrito a quem
                    precisa.
                </p>
                <p>
                    Nenhum sistema é imune a falhas. Se ocorrer um incidente que possa causar risco ou dano relevante a você,
                    avisaremos você e a ANPD nos prazos da regulamentação.
                </p>
            </Section>

            <Section n={9} title="Cookies e armazenamento no navegador">
                <p>
                    Guardamos no seu navegador o necessário para o site funcionar, como a sua sessão, o tema escolhido e o
                    rascunho do checkout.{' '}
                    {MARKETING_OFFERED
                        ? 'Com o seu consentimento, usamos também o Pixel da Meta para medir os nossos anúncios no Facebook e no Instagram.'
                        : 'Não usamos cookies de publicidade nem de medição de audiência.'}
                </p>
                <p>
                    As aulas em vídeo são exibidas por serviços de terceiros (YouTube, Vimeo ou Panda Video), que podem usar
                    cookies próprios. Esses players só carregam com o seu consentimento, que você pode retirar quando quiser.
                    O detalhe de cada item está na <Link to={COOKIES_PATH} className={link}>Política de Cookies</Link>.
                </p>
            </Section>

            <Section n={10} title="Decisões automatizadas">
                <p>
                    A cópia das operações é automática, mas segue apenas o portfólio e os limites que você escolheu, e você pode
                    pausá-la a qualquer momento. Não tomamos decisões automatizadas com base no seu perfil.
                </p>
            </Section>

            <Section n={11} title="Menores de idade">
                <p>A plataforma é destinada a maiores de 18 anos. Não tratamos, de forma intencional, dados de crianças e adolescentes.</p>
            </Section>

            <Section n={12} title="Alterações">
                <p>
                    Podemos atualizar esta política. Mudanças relevantes serão avisadas por e-mail ou na plataforma antes de
                    entrarem em vigor. A versão e a data ficam no topo desta página. Veja também os{' '}
                    <Link to={TERMS_PATH} className={link}>Termos de Uso</Link>.
                </p>
            </Section>
        </LegalDoc>
    );
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
    return (
        <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-foreground">
                    <tr>{head.map(h => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-border">
                    {rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-3 py-2 align-top">{c}</td>)}</tr>)}
                </tbody>
            </table>
        </div>
    );
}

const Name = ({ children }: { children: ReactNode }) => <code className="whitespace-nowrap font-mono text-[11px] text-foreground">{children}</code>;

// Every key the site keeps in the browser (grep localStorage/sessionStorage in src) and every third party that may
// set cookies. A new key or a new third party is a new row here, and an optional one also a kind in lib/consent.ts
export function CookiePolicyPage() {
    return (
        <LegalDoc title="Política de Cookies">
            <Section n={1} title="O que são cookies">
                <p>
                    Cookies são pequenos arquivos que um site guarda no seu navegador. Recursos parecidos, como o armazenamento
                    local (localStorage) e o de sessão (sessionStorage), fazem o mesmo papel: lembrar informações entre uma
                    página e outra. Nesta política, chamamos todos eles de cookies.
                </p>
                <p>
                    Esta política complementa a <Link to={PRIVACY_PATH} className={link}>Política de Privacidade</Link> do
                    Trademetric Mirror, operado por <strong>{COMPANY.legalName}</strong>, CNPJ {COMPANY.cnpj}.
                </p>
            </Section>

            <Section n={2} title="Em resumo">
                <List>
                    {MARKETING_OFFERED ? (
                        <li><strong>Marketing só com o seu consentimento:</strong> o Pixel da Meta mede os nossos anúncios no Facebook e no Instagram, e só carrega se você permitir. Não vendemos dados.</li>
                    ) : (
                        <li><strong>Não usamos cookies de publicidade</strong>, de perfil nem de medição de audiência, e não vendemos dados.</li>
                    )}
                    <li><strong>Usamos só o necessário</strong> para o site funcionar. Esses não podem ser desligados pelo site, porque sem eles não é possível entrar na conta nem concluir uma assinatura.</li>
                    <li><strong>Os vídeos das aulas</strong> vêm de players de terceiros, que podem usar cookies próprios. Eles só carregam com o seu consentimento.</li>
                </List>
            </Section>

            <Section n={3} title="Necessários">
                <p>
                    Ficam no seu navegador e não são enviados a terceiros. Base legal: execução do contrato e legítimo interesse
                    em manter o site funcionando (LGPD, art. 7º, V e IX).
                </p>
                <Table head={['Nome', 'Para que serve', 'Duração']} rows={[
                    [<Name>token</Name>, 'Mantém você conectado à sua conta.', 'Até você sair ou a sessão expirar.'],
                    [<Name>tdm-cookie-consent</Name>, 'Guarda a sua escolha sobre os cookies opcionais.', 'Até você mudar a escolha ou limpar o navegador.'],
                    [<Name>tdm-checkout-…</Name>, 'Guarda o rascunho do checkout enquanto você assina um portfólio (armazenamento de sessão).', 'Até concluir a assinatura ou fechar a aba.'],
                    ...(MARKETING_OFFERED ? [[<Name>tdm-pixel-purchase</Name>, 'Só com os cookies de marketing permitidos: guarda o valor do plano escolhido para registrar a compra quando você volta da Stripe (armazenamento de sessão).', 'Até voltar da Stripe ou fechar a aba.']] : []),
                    [<Name>tdm-after-verify</Name>, 'Leva você de volta ao checkout depois de confirmar o e-mail.', 'Apagado quando você volta ao checkout.'],
                    [<Name>tdm-origin</Name>, 'Guarda a campanha do link que trouxe você (por exemplo, o anúncio), para registrá-la no seu cadastro. Não contém dados pessoais e não é enviado a terceiros.', '30 dias, ou até você limpar o navegador.'],
                    [<Name>theme</Name>, 'Lembra o tema claro ou escuro.', 'Até você limpar o navegador.'],
                    [<Name>mirror:sidebar-rail</Name>, 'Lembra se o menu lateral está recolhido.', 'Até você limpar o navegador.'],
                    [<><Name>hosting-offer-later</Name>, <Name>hosting-offer-later-…</Name></>, 'Lembra que você pediu para ver a oferta da execução na nuvem mais tarde.', '7 dias, ou até você limpar o navegador.'],
                ]} />
            </Section>

            <Section n={4} title="Opcionais: vídeos de terceiros">
                <p>
                    As aulas da Área Educacional são exibidas pelo player do serviço onde o vídeo está hospedado. Ao carregar, o
                    player pode guardar cookies próprios e receber dados técnicos, como o seu endereço IP e o navegador, sob a
                    política de privacidade de cada serviço. Por isso, ele só carrega depois do seu consentimento (LGPD, art. 7º, I).
                    Sem ele, o resto do site funciona normalmente e o vídeo mostra um aviso no lugar.
                </p>
                <Table head={['Serviço', 'Como usamos', 'Política do serviço']} rows={[
                    ['YouTube (Google)', 'Modo de privacidade aprimorada (youtube-nocookie.com).', <a href="https://policies.google.com/privacy" target="_blank" rel="noopener noreferrer" className={link}>policies.google.com/privacy</a>],
                    ['Vimeo', 'Com o pedido de não rastrear (dnt) ativado, sem cookies de medição.', <a href="https://vimeo.com/legal/privacy/cookies" target="_blank" rel="noopener noreferrer" className={link}>vimeo.com/legal</a>],
                    ['Panda Video', 'Player padrão.', <a href="https://www.pandavideo.com/br/nossos-termos/politica-de-cookies" target="_blank" rel="noopener noreferrer" className={link}>pandavideo.com/br</a>],
                ]} />
            </Section>

            {MARKETING_OFFERED && (
                <Section n={5} title="Opcionais: marketing (Pixel da Meta)">
                    <p>
                        Usamos o Pixel da Meta para saber quantas pessoas chegam pelos nossos anúncios no Facebook e no
                        Instagram e o que fazem aqui: as páginas visitadas, o portfólio visto, o início do checkout, o e-mail
                        informado para a simulação (só o fato, não o e-mail), o cadastro e a compra, com o valor do plano. Com
                        isso medimos e melhoramos as campanhas. A Meta recebe esses eventos com identificadores do navegador e
                        os trata também como controladora, sob a política dela, inclusive fora do Brasil.
                    </p>
                    <p>
                        Só carrega com o seu consentimento (LGPD, art. 7º, I). Não enviamos o seu nome, e-mail, telefone nem CPF.
                    </p>
                    <Table head={['Nome', 'Para que serve', 'Duração']} rows={[
                        [<Name>_fbp</Name>, 'Identifica o navegador para a Meta ligar as visitas aos anúncios.', '90 dias.'],
                        [<Name>_fbc</Name>, 'Guarda o clique no anúncio que trouxe você, quando houver.', '90 dias.'],
                        ['Cookies da Meta', 'Cookies dos domínios da Meta (facebook.com), sob a política dela.', <a href="https://www.facebook.com/privacy/policies/cookies/" target="_blank" rel="noopener noreferrer" className={link}>facebook.com/privacy</a>],
                    ]} />
                </Section>
            )}

            <Section n={MARKETING_OFFERED ? 6 : 5} title="Pagamentos">
                <p>
                    O pagamento das assinaturas é feito na página da Stripe, fora deste site. Lá, a Stripe usa cookies próprios,
                    necessários para o pagamento e para a prevenção de fraudes, sob a{' '}
                    <a href="https://stripe.com/br/legal/cookies-policy" target="_blank" rel="noopener noreferrer" className={link}>política de cookies da Stripe</a>.
                    O Mirror não tem acesso a eles.
                </p>
            </Section>

            <Section n={MARKETING_OFFERED ? 7 : 6} title="Como mudar a sua escolha">
                <List>
                    <li>
                        Em <button type="button" onClick={openCookiePreferences} className={link}>Preferências de cookies</button>, também
                        no rodapé de todas as páginas, você liga ou desliga os opcionais quando quiser. A retirada do consentimento
                        vale a partir dali e não afeta o que foi feito antes.
                    </li>
                    <li>
                        Nas configurações do seu navegador, você pode apagar ou bloquear cookies e dados de sites. Bloquear os
                        necessários impede o login.
                    </li>
                </List>
            </Section>

            <Section n={MARKETING_OFFERED ? 8 : 7} title="Alterações e contato">
                <p>
                    Se passarmos a usar um novo tipo de cookie opcional, atualizaremos esta
                    política e pediremos o seu consentimento antes de usá-lo. Dúvidas e pedidos sobre os seus dados: <Mail />.
                </p>
            </Section>
        </LegalDoc>
    );
}

export function TermsPage() {
    return (
        <LegalDoc title="Termos de Uso">
            <Section n={1} title="A plataforma e quem a opera">
                <p>
                    O Trademetric Mirror ("Mirror" ou "plataforma") é operado por <strong>{COMPANY.legalName}</strong>, CNPJ
                    {' '}{COMPANY.cnpj}, com sede na {COMPANY.address} ("Trademetric"). Atendimento: <Mail />.
                </p>
                <p>
                    A Trademetric <strong>fornece a tecnologia</strong>: o software que replica operações entre contas
                    MetaTrader 5, a página em que os portfólios são publicados e, se você quiser, a execução na nuvem.
                </p>
                <p>
                    Quem cria, opera e vende os portfólios são os <strong>traders</strong>, profissionais independentes
                    identificados na página de cada portfólio. A Trademetric não cria estratégias, não decide operações, não
                    recomenda traders nem portfólios, não é corretora e não guarda o seu dinheiro.
                </p>
                <p>Ao criar uma conta, você declara que leu e aceita estes Termos e a <Link to={PRIVACY_PATH} className={link}>Política de Privacidade</Link>.</p>
            </Section>

            <Section n={2} title="Quem é quem">
                <List>
                    <li><strong>Cliente:</strong> você, que assina um portfólio e recebe as cópias na sua conta.</li>
                    <li><strong>Trader:</strong> quem publica um portfólio na plataforma e vende a assinatura dele.</li>
                    <li><strong>Trademetric:</strong> a fornecedora da tecnologia que liga os dois.</li>
                </List>
            </Section>

            <Section n={3} title="O que você contrata, e com quem">
                <List>
                    <li><strong>Com o trader:</strong> a assinatura do portfólio. O preço, os planos e as condições são dele, e é ele quem responde pelas estratégias, pelas operações e pelas informações do portfólio.</li>
                    <li><strong>Com a Trademetric:</strong> o uso da plataforma (a sua conta, o software de cópia e o painel) e, se você contratar, a execução na nuvem, cobrada à parte pela Trademetric.</li>
                </List>
                <p>
                    A cópia é automática e igual para todos os assinantes de um portfólio: quando o trader abre ou fecha uma
                    operação, a mesma ordem é enviada à sua conta, no limite de contratos do seu plano.
                </p>
                <List>
                    <li><strong>Você decide:</strong> qual portfólio copiar, o plano, o tamanho, quando pausar e quando parar.</li>
                    <li><strong>A execução é da sua corretora:</strong> o Mirror envia a ordem, e é a corretora que a aceita, recusa e liquida.</li>
                    <li><strong>Ninguém movimenta o seu dinheiro:</strong> nem o trader nem a Trademetric recebem depósitos, fazem saques ou transferências da sua conta.</li>
                    <li><strong>Não é recomendação personalizada:</strong> ninguém avalia o seu perfil, os seus objetivos nem a sua situação financeira. Avalie se o serviço é adequado para você.</li>
                </List>
            </Section>

            <Section n={4} title="Quem pode usar">
                <List>
                    <li>Maiores de 18 anos, com CPF próprio.</li>
                    <li>Titulares da conta MetaTrader 5 que será usada, em corretora de sua escolha.</li>
                    <li>Uma conta no Mirror por pessoa, com dados verdadeiros e atualizados.</li>
                </List>
                <p>Você é responsável por guardar a sua senha e pelo que for feito com a sua conta.</p>
            </Section>

            <Section n={5} title="Como a cópia funciona e os seus limites">
                <List>
                    <li><strong>Preço e horário diferentes:</strong> a sua ordem é enviada depois da original e pode ser executada a outro preço. O resultado da sua conta não será igual ao do portfólio copiado.</li>
                    <li><strong>Ordens que não saem:</strong> a corretora pode recusar uma ordem, e a conta pode não ter margem. Nesses casos a cópia não é feita, ou é feita em tamanho menor.</li>
                    <li><strong>No seu computador:</strong> o MetaTrader 5 precisa ficar aberto e conectado. Se o computador desligar, hibernar ou perder a internet, a sua conta deixa de receber as ordens, inclusive as de saída.</li>
                    <li><strong>Na nuvem:</strong> o terminal roda em servidores da Trademetric, com a senha de negociação que você fornece. Você pode pausar ou remover a hospedagem quando quiser, e trocar a senha na corretora encerra o nosso acesso.</li>
                    <li><strong>Licença encerrada ou pausada:</strong> a cópia deixa de abrir operações novas. As que estiverem abertas continuam seguindo o portfólio até fechar.</li>
                </List>
            </Section>

            <Section n={6} title="Riscos">
                <List>
                    <li><strong>Você pode perder dinheiro.</strong> Em mercados alavancados, como os de contratos futuros, a perda pode ser maior que o capital depositado.</li>
                    <li><strong>O mercado é volátil</strong> e pode mudar depressa, sobretudo em períodos de instabilidade.</li>
                    <li><strong>Resultados passados não garantem resultados futuros.</strong> Os números exibidos e as simulações do checkout são históricos, anteriores a custos como corretagem, emolumentos, slippage e a mensalidade.</li>
                    <li><strong>Cada portfólio tem os seus riscos.</strong> A página do portfólio mostra o histórico registrado na plataforma, a maior queda e o capital sugerido pelo trader. Leia antes de assinar.</li>
                    <li><strong>A ordem em que os portfólios aparecem não é recomendação.</strong> A ordem padrão do catálogo é uma conta: o retorno dos últimos 12 meses dividido pela maior queda do período. Você pode ordenar por outros critérios, e os destaques do painel são os portfólios publicados mais recentemente.</li>
                </List>
            </Section>

            <Section n={7} title="Regras para os traders">
                <List>
                    <li>Só publica portfólios quem foi habilitado pela Trademetric como trader.</li>
                    <li>O trader responde por ter as autorizações que a atividade dele exige, inclusive o credenciamento como analista de valores mobiliários quando o portfólio opera valores mobiliários. A Trademetric pode pedir a comprovação e tirar um portfólio do ar.</li>
                    <li>As informações do portfólio devem ser verdadeiras, sem promessa de rentabilidade, e com os conflitos de interesse declarados.</li>
                    <li>Os dados dos clientes só podem ser usados para atender quem assinou e para cumprir as obrigações da atividade.</li>
                    <li>A relação entre cada trader e a Trademetric segue contrato próprio.</li>
                </List>
            </Section>

            <Section n={8} title="Preço, pagamento e cancelamento">
                <List>
                    <li><strong>Preço do portfólio:</strong> definido pelo trader e mostrado antes do pagamento.</li>
                    <li><strong>Pagamento:</strong> pelo meio indicado na página do portfólio, que pode ser o checkout da plataforma, processado pela Stripe, ou a página de pagamento do próprio trader.</li>
                    <li><strong>Renovação:</strong> no checkout da plataforma, a assinatura se renova automaticamente a cada período, com cobrança no meio de pagamento cadastrado.</li>
                    <li><strong>Cancelamento:</strong> a assinatura paga no checkout da plataforma é cancelada na página Minhas assinaturas, quando você quiser e sem multa, e o acesso continua até o fim do período já pago. A que foi paga na página do trader é cancelada com ele.</li>
                    <li><strong>Arrependimento:</strong> você pode desistir da contratação em até 7 dias, contados da compra, e receber de volta o valor pago. Peça ao trader ou por <Mail />, que encaminhamos. A devolução é feita por quem recebeu o pagamento.</li>
                    <li><strong>Nuvem:</strong> é um serviço da Trademetric, opcional, cobrado à parte quando você conecta a conta e cancelado na página Minhas assinaturas.</li>
                    <li><strong>Códigos de lançamento:</strong> são emitidos pelo trader e dão acesso gratuito por um período, uma vez por pessoa e por portfólio, contado a partir da conexão da conta.</li>
                    <li><strong>Mudança de preço:</strong> será avisada com antecedência e vale a partir da renovação seguinte.</li>
                </List>
            </Section>

            <Section n={9} title="O que não é permitido">
                <List>
                    <li>Usar conta MetaTrader 5 de outra pessoa ou compartilhar a sua licença.</li>
                    <li>Revender, redistribuir ou divulgar os sinais e as operações copiadas.</li>
                    <li>Copiar, modificar ou fazer engenharia reversa do software do Mirror.</li>
                    <li>Usar o serviço para fraude, manipulação de mercado ou qualquer fim ilegal.</li>
                </List>
            </Section>

            <Section n={10} title="Responsabilidades">
                <List>
                    <li><strong>Do trader:</strong> as estratégias, as operações e as informações do portfólio dele.</li>
                    <li><strong>Da Trademetric:</strong> o funcionamento da plataforma, que é replicar as ordens como você configurou, manter a nuvem que você contratou e proteger os seus dados.</li>
                </List>
                <p>
                    Trabalhamos para manter a plataforma disponível e avisamos quando houver manutenção, mas não prometemos
                    funcionamento ininterrupto. A Trademetric não responde pelo resultado das operações, pelas decisões do
                    trader, por atos ou falhas da corretora, nem por falhas do seu computador, da sua internet ou de
                    configurações feitas por você.
                </p>
                <p>Nada nestes Termos afasta os direitos que a lei garante ao consumidor.</p>
            </Section>

            <Section n={11} title="Suspensão e encerramento">
                <p>
                    Você pode encerrar a sua conta quando quiser, pela página Minhas assinaturas ou por <Mail />. Podemos suspender ou
                    encerrar uma conta que descumpra estes Termos ou a lei, com aviso.
                </p>
                <p>
                    Se um portfólio sair do ar, por decisão do trader ou da Trademetric, ele deixa de ser vendido, e as licenças
                    já pagas continuam valendo até o fim do período.
                </p>
            </Section>

            <Section n={12} title="Propriedade intelectual">
                <p>
                    O software, a marca e o conteúdo da plataforma pertencem à Trademetric ou a quem os licenciou. As estratégias
                    e o conteúdo de cada portfólio pertencem ao trader. A assinatura dá a você o direito de usar o serviço,
                    pessoal e intransferível, enquanto ela durar.
                </p>
            </Section>

            <Section n={13} title="Alterações destes Termos">
                <p>
                    Podemos atualizar estes Termos. Mudanças relevantes serão avisadas por e-mail ou na plataforma antes de
                    entrarem em vigor. Se você não concordar, pode cancelar a assinatura e encerrar a conta.
                </p>
            </Section>

            <Section n={14} title="Lei e foro">
                <p>Estes Termos seguem a lei brasileira. Fica eleito o foro do domicílio do consumidor.</p>
            </Section>
        </LegalDoc>
    );
}
