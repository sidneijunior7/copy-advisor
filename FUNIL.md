# Funil de vendas do Mirror

O objetivo é um funil barato, simples e que rode sozinho.

O **Mirror** guarda as informações de cada cliente e envia os e-mails. O **n8n** guarda as regras e os textos e decide o que sai em cada momento. O **WhatsApp** usa a API oficial da Meta e só fala com quem autorizou no cadastro.

```
Anúncios / YouTube ─► marketplace ─► cadastro grátis no Mirror ─► aulas ─► portfólios ─► assinatura
                                            │ (WhatsApp opcional + autorização)
                                            ▼
Mirror (fonte da verdade)                          n8n "TDM Funil - Régua" (a cada 30 min, 8h–21h)
 GET  /integrations/funnel/users  ───────────────►  lê em que etapa cada cliente está
 POST /integrations/funnel/email  ◄───────────────  e-mail (o Mirror põe o link "parar de receber")
 POST /integrations/funnel/whatsapp-optout ◄──────  quem respondeu SAIR (sub-workflow "TDM Funil - SAIR")
                                                    WhatsApp: templates pela Graph API (número do Atendimento IA)
                                                    MySQL: funil_envios (nunca repete) e funil_contatos
```

## Onde fica cada parte

| Parte | Onde |
|---|---|
| Telefone e autorização no cadastro e no checkout | `frontend/src/components/WhatsAppOptIn.tsx`, `Register.tsx`, `checkout/AccountSteps.tsx` |
| O cliente muda as preferências | Minhas assinaturas → card **Comunicações** (`ContactCard.tsx`, `PUT /me/contact`) |
| Etapa de cada cliente, envio de e-mail, SAIR | `funnel.py` e as rotas `/integrations/funnel/*` em `server.py` (testes em `tests/test_funnel.py`) |
| Colunas novas | migração `0035_funnel`: `users.phone`, `users.whatsapp_opt_in_at`, `users.funnel_stopped_at` |
| Regras e textos da régua | `tools/n8n/decidir.js` (testes: `node tools/n8n/decidir.test.js`) |
| Montar e atualizar os workflows | `tools/n8n/build_regua.py`, `build_sair.py`, `build_templates.py` (leem `N8N_URL` e `N8N_API_KEY` do `.env`) |
| Tabelas do funil | MySQL do n8n (`automations/mysql`): `funil_envios`, `funil_contatos` |

O e-mail de checkout abandonado para quem informou o e-mail no simulador já existe no Mirror (`leads.py`, 1 h e 24 h depois). A régua não repete esse e-mail: no checkout abandonado ela só manda o WhatsApp.

## A régua

Cada cliente recebe **no máximo uma mensagem por rodada**: a primeira regra que vale para ele e que ainda não foi enviada. Nada sai à noite.

| Passo | Canal | Quando |
|---|---|---|
| `boas_vindas` | WhatsApp (template `tdm_boas_vindas`, utilidade) | de 10 min até 2 dias depois do cadastro, com autorização |
| `boas_vindas` | e-mail | de 30 min até 2 dias depois do cadastro |
| `checkout_pendente` | WhatsApp (template `tdm_checkout_pendente`, marketing) | de 1 h até 24 h depois de começar a contratar sem pagar |
| `aulas_d2` | e-mail | de 2 a 4 dias depois do cadastro, sem nenhuma aula assistida |
| `portfolios_d5` | e-mail | de 5 a 8 dias depois do cadastro, sem ter começado a contratar |
| `assinante_boas_vindas` | e-mail | até 3 dias depois de assinar (o texto muda se falta conectar a conta MT5) |
| `conectar_d2` | e-mail | de 2 a 10 dias depois de assinar, ainda sem conta MT5 conectada |
| `cancelamento` | e-mail | até 7 dias depois de a cópia terminar (pesquisa de uma linha) |

### Como mudar um texto ou um prazo

O mais rápido é editar o nó **Decidir envios** direto no n8n. Mas a próxima vez que alguém rodar `build_regua.py`, ele sobrescreve o nó com o que está em `tools/n8n/decidir.js`.

O caminho recomendado:
1. editar `tools/n8n/decidir.js`;
2. rodar `node tools/n8n/decidir.test.js`;
3. desativar a régua no n8n;
4. rodar `python tools/n8n/build_regua.py`;
5. reativar a régua.

Os textos são educativos e trazem o aviso de risco. Eles não recomendam um portfólio específico. O único que cita um portfólio é o de checkout pendente, e cita o que a própria pessoa escolheu.

## Custos

- **E-mail:** sai pelo SMTP que o Mirror já usa, sem custo extra.
- **WhatsApp:** a Meta cobra cada template entregue. Pelos valores que conhecemos, o de utilidade custa uns R$ 0,04 e o de marketing uns R$ 0,35. Confira a tabela atual no Business Manager.
- **Respostas a quem escreve:** são gratuitas quando enviadas em até 24 h depois da mensagem da pessoa.
- **Limite por lead:** no máximo 2 templates por lead.

## Para ligar (checklist)

1. [ ] Revisar os textos (`tools/n8n/decidir.js` e `build_templates.py`) e a Política de Privacidade (versão 1.2: WhatsApp, e-mails de orientação, Meta e OpenAI).
2. [ ] Commit e push no `hub-v3`.
3. [ ] No Easypanel, em `trademetric/tdm_mirror`, criar a variável `FUNNEL_API_KEY`. O valor é o mesmo do `.env` local e da credencial **Mirror Funil (X-Funnel-Key)** no n8n.
4. [ ] Implantar o `tdm_mirror`. A migração 0035 roda no start. Depois, conferir que `/integrations/funnel/users` responde 401 sem a chave.
5. [ ] No n8n, executar uma vez **TDM Funil - Enviar templates para a Meta** e esperar a aprovação no WhatsApp Manager.
6. [ ] Ligar o SAIR: no **Workflow de Validação API WhatsApp**, chamar **TDM Funil - SAIR** antes do **TDM - Atendimento IA** e seguir para a IA só quando vier `handled = false`.
7. [ ] Rodar **TDM Funil - Régua** uma vez por **Testar agora**, conferir a execução, e então ativar.

Até a Meta aprovar os templates, os envios de WhatsApp falham e ficam visíveis na execução do n8n. Eles não são registrados como enviados, então saem sozinhos depois da aprovação, enquanto ainda estiverem dentro da janela da regra. Os e-mails funcionam desde o passo 4.

## Próximos passos

- **IA de atendimento com contexto:** ela pode ler `funil_contatos` pelo telefone e saber, por exemplo, que a pessoa "tem conta, assistiu 1 de 5 aulas e começou a contratar o portfólio X".
- **SQL do Atendimento IA:** as consultas montam o SQL colando o texto da mensagem (por exemplo, `Criar o Lead` e `Registrar Mensagem de Entrada`). Uma mensagem com aspas quebra a consulta, e alguém mal-intencionado pode explorar isso. Use os parâmetros do nó MySQL (`queryReplacement`), como na régua.
- **Origem do cadastro:** guardar UTM e `fbclid` no cadastro para medir a conversão por campanha.
