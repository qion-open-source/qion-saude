# Plano de Ação — Substituição SumUp → Asaas, cobrança multiemissor (PF/PJ) e envio multicanal (WhatsApp + e-mail)

**Natureza:** instrução de trabalho para a **Claude Cowork (local)**. **Não** é um prompt executável
pelo Claude Code — o Claude Code só executa os `docs/prompt_*.md` que a Cowork formalizar a partir
deste documento.
**Origem:** investigação somente leitura do repositório (sessão Claude Code em nuvem, 26/09/2026,
`main` em `8ca4a41`), consolidando três rodadas de revisão com Augusto: (1) substituição da SumUp
pelo Asaas após a descontinuação unilateral da API da SumUp; (2) cadastro de `n` empresas de
pagamento com até duas credenciais ativas por administrador (uma PF, uma PJ); (3) token do botão CTA
resolvido conforme o emissor; (4) envio obrigatório por e-mail (Brevo) e por WhatsApp, cada um
quando disponível.
**Limitação conhecida da investigação de origem:** `docs.asaas.com` estava bloqueado pela rede da
sessão em nuvem — **todo fato sobre a API do Asaas neste documento é hipótese a confirmar** (Anexo B),
nunca premissa.
**Destino após a formalização:** este arquivo acompanha o commit do primeiro prompt gerado (regra de
ouro do `CLAUDE.md`: nunca fica `??`) e é arquivado em `docs/archive/` pelo Passo 1 de
`docs/prompt_governanca_versao.md` quando a frente for concluída.

---

## 1. Missão da Cowork

Ler, **verificar contra o código e contra as fontes oficiais**, revisar criticamente e formalizar o
plano de ação oficial desta frente, produzindo os artefatos abaixo. A Cowork não escreve nem altera
código em `app/**`, `tests/**`, `scripts/**` ou `deploy/**`, não executa migrations e não roda a
aplicação — ela investiga, decide com Augusto e redige.

| # | Entregável | Onde fica |
|---|---|---|
| E1 | Relatório de verificação do diagnóstico (Anexo C): cada afirmação marcada **confirmada**, **divergente** (com a evidência real) ou **obsoleta** | Resposta a Augusto + seção "Diagnóstico" de cada prompt |
| E2 | Relatório de verificação da API Asaas e Brevo (Anexo B), com URL oficial citada por item | Idem + seção "Fontes" da especificação |
| E3 | Decisões D10–D25 apresentadas, respondidas e registradas (§4) | §0 da especificação + seção "Decisões" dos prompts |
| E4 | Especificação atualizada: `docs/especificacao_integracao_pagamentos_whatsapp.md` (manter o nome do arquivo — é referenciado por outros docs; o título interno passa a cobrir "Cobrança multiemissor via WhatsApp e e-mail") | `docs/` |
| E5 | Quatro prompts canônicos (§5), gerados pela skill `qion-prompt-canonico` | `docs/prompt_pagamentos_asaas_p{1..4}_*.md` |
| E6 | Painel "Backlog QiON — Sequenciamento" e memória da Cowork atualizados (itens novos; itens SumUp obsoletos marcados como tal) | Painel/memória da Cowork |
| E7 | Após cada execução do Claude Code: verificação por diff (skill `qion-prompt-canonico`, etapa de verificação) | Resposta a Augusto |

---

## 2. Regras de conduta (vinculantes para a Cowork nesta tarefa)

1. **Somente leitura no código.** Edição permitida só em `docs/*.md` (especificação, prompts, este
   plano) e nos artefatos próprios da Cowork (painel, memória).
2. **Nada é presumido.** Afirmação sobre o código → conferir no arquivo:linha real em
   `C:\Dev\qion` atualizado (`git pull --ff-only` em `main` antes). Afirmação sobre API externa →
   conferir na documentação oficial e citar a URL. Onde não for possível confirmar, o prompt diz
   explicitamente "confirmar no início do lote X; em divergência, parar e perguntar".
3. **Gate de decisão.** Nenhum prompt é considerado pronto enquanto houver decisão D10–D25 sem
   resposta de Augusto. Recomendações deste documento são ponto de partida, não decisão.
4. **Padrões canônicos são vinculantes** e devem aparecer no texto de cada prompt: `CLAUDE.md`,
   `docs/padroes_canonicos.md` (em especial §4 preâmbulo, §6 async×sync, §7 verificação prévia de
   template, §9 separação de fontes de identidade), `docs/design_system.md`,
   `docs/js_architecture.md`, `docs/template_architecture.md`,
   `docs/especificacao_crud_lista_gerenciavel.md` (CR*, L1–L4, BR*),
   `docs/protocolo_branch_push_pr_prompts.md`.
5. **Nunca** incluir bump de versão, tag ou `CHANGELOG.md` em plano ou prompt.
6. **Nunca** propor `permissions.allow` para `git`/`rm` nem contornos ao classificador de auto mode
   (`CLAUDE.md`, seção própria). Mensagens de commit sugeridas nos prompts: no formato vigente do `CLAUDE.md`
   (este plano remete à regra em vez de copiá-la, item 22.12).
7. **Sinalização coevolutiva:** toda divergência entre este plano, a memória da Cowork e os padrões
   canônicos — e todo defeito análogo encontrado em outro módulo — vai para o relatório a Augusto,
   mesmo que fora de escopo (§7 deste documento já lista os conhecidos).
8. **Dimensionamento dos prompts:** cada prompt deve caber numa execução do Claude Code com contexto
   saudável — alvo de 3 a 5 lotes por prompt. Se a revisão aumentar o escopo de um prompt além
   disso, dividir, nunca comprimir lotes.

---

## 3. Roteiro de trabalho da Cowork (fases A–G)

### Fase A — Preparação

- `git switch main && git pull --ff-only` em `C:\Dev\qion`; registrar o hash de `HEAD`.
- Confirmar a última migration (`ls app/migrations | tail -3`). Este plano foi escrito com `068` como
  última (`069`, `070` e `071` nos anexos); em 06/12/2026 a última era `093` e o P1 usa `094` e `095`.
  Reconfirmar a numeração no instante de cada prompt.
- Ler integralmente: este documento; `docs/especificacao_integracao_pagamentos_whatsapp.md`;
  `docs/prompt_integracao_pagamentos_whatsapp_fase1_mvp_sumup.md` (modelo estrutural de prompt desta
  mesma frente); `docs/parecer_tecnico_cancelamento_checkouts_expirados_pagamentos.md`;
  `docs/padroes_canonicos.md`; `docs/protocolo_branch_push_pr_prompts.md`;
  `docs/especificacao_crud_lista_gerenciavel.md`.
- Ler o código de referência listado no Anexo C.

### Fase B — Verificação do diagnóstico (entregável E1)

Percorrer o Anexo C item a item. Para cada item: conferir, marcar o status e, se divergente,
anotar a evidência real (arquivo:linha). Divergência que mude o desenho (ex.: já existe tabela de
empresas de pagamento, já existe fila de e-mail) → revisar a seção correspondente deste plano antes
de seguir.

### Fase C — Verificação externa (entregável E2)

Percorrer o Anexo B (Asaas A1–A16, Brevo B1–B3) na documentação oficial. Para cada item: fato
confirmado + URL, ou "não confirmado" + como o prompt vai tratar (ex.: teste de sandbox no Lote X
antes de fixar o literal). Itens que invalidem uma recomendação do §4 → reabrir a decisão.

### Fase D — Levantamento de dados (insumo das decisões)

Pedir a Augusto que rode, **somente leitura**, no banco de produção (`app.qion.site`) e, se
existirem, nos clientes multicliente — ou rodar na cópia local, deixando claro qual base foi usada:

```sql
-- cobranças SumUp ainda abertas (decide D16 e a ordem de remoção)
SELECT COUNT(*) FROM transacoes_financeiras WHERE gateway_nome = 'sumup' AND status = 'pendente';
SELECT COUNT(*) FROM usuario_pagamento_config;
-- cobertura de dados do pagador (decide D11 e mede o alcance do canal e-mail)
SELECT COUNT(*) AS total,
       SUM(cpf IS NULL OR TRIM(cpf) = '') AS sem_cpf,
       SUM(email IS NULL OR TRIM(email) = '') AS sem_email,
       SUM(telefone IS NULL OR TRIM(telefone) = '') AS sem_telefone
FROM pessoas WHERE ativo = 1;
-- quantos administradores existem (risco R5)
SELECT COUNT(*) FROM usuarios WHERE papel = 'administrador' AND ativo = 1;
-- PJs do administrador (decide D20)
SELECT pj.id, pj.nome_fantasia, pj.ativo FROM pessoas_juridicas pj
JOIN usuarios u ON u.id = pj.usuario_id WHERE u.papel = 'administrador';
```

### Fase E — Gate de decisões (entregável E3)

Apresentar a Augusto as decisões do §4 **agrupadas por prompt** (as de P1 primeiro, para destravar a
execução), com a recomendação, a alternativa e o impacto de cada uma, já atualizadas pelas fases
B–D. Registrar as respostas com data. Decisão recusada ou alterada → propagar para modelo de dados,
fluxos, lotes e critérios de aceite antes da Fase F.

### Fase F — Formalização (entregáveis E4 e E5)

1. **Especificação (E4).** Atualizar `docs/especificacao_integracao_pagamentos_whatsapp.md`:
   - novo §0.2 "Troca de gateway SumUp → Asaas (26/09/2026)" + tabela de decisões D10–D25;
   - marcar D6 como **superada** (mesmo padrão já usado em D5), sem apagar o histórico;
   - reescrever §3–§12 para o desenho do Anexo A (empresas/credenciais, emissor PF/PJ, webhook por
     credencial, envio multicanal, novo mapeamento de status);
   - corrigir a divergência já conhecida do §3 (`interpretar_webhook()` e
     `obter_gateway(usuario_id, conn)` não existem no código);
   - substituir as "Sources" SumUp pelas URLs oficiais Asaas/Brevo confirmadas na Fase C.
2. **Prompts (E5).** Gerar os quatro prompts do §5 com a skill `qion-prompt-canonico`, cada um
   aprovado no checklist do §6 antes de ser entregue.

### Fase G — Acompanhamento (entregáveis E6 e E7)

- Atualizar painel e memória: itens P1–P4 com dependências; itens SumUp pendentes
  (`prompt_verificacao_hmac_merchant_code_pagamentos_sumup.md`, "Fase 13" do backlog) marcados como
  **obsoletos pela troca de gateway** — o arquivamento físico fica para o Passo 1 da governança.
- Após cada execução do Claude Code: verificar por diff contra os critérios de aceite do prompt,
  antes de liberar o seguinte.

---

## 4. Decisões a submeter a Augusto (Fase E)

Recomendações da investigação de origem. A coluna "Prompt" indica o primeiro prompt que depende da
resposta.

| # | Decisão | Recomendação | Prompt |
|---|---|---|---|
| D10 | Objeto de cobrança no Asaas: cobrança avulsa (`/payments`) × link de pagamento (`/paymentLinks`) | Cobrança avulsa com `billingType=UNDEFINED` (paciente escolhe PIX/boleto/cartão na fatura). O link de pagamento é reutilizável e abre pagamento em duplicidade | P2 |
| D11 | Pagador sem CPF (o Asaas exige cliente com `cpfCnpj` — confirmar A4) | Bloquear a emissão com mensagem clara, reaproveitando `validar_cpf`. Alternativa: pedir o CPF no próprio formulário de emissão | P3 |
| D12 | Status que dão baixa | `RECEIVED` e `CONFIRMED` → `dar_baixa`; `RECEIVED_IN_CASH` → baixa com `forma='dinheiro'`; `OVERDUE`/`PENDING` → só `gateway_status_bruto` | P3 |
| D13 | Estorno/chargeback (agora existem como eventos) | Só registrar em `gateway_status_bruto` e no log; estorno automático fica para prompt futuro | P3 |
| D14 | Registro do webhook na conta Asaas | Automático via API ao ativar a credencial, com token gerado pelo QiON (`secrets.token_urlsafe`) e URL própria da credencial; registro manual no painel como alternativa documentada na tela | P2 |
| D15 | Descrição enviada ao Asaas (sigilo em saúde, LGPD) | Genérica: "Serviços — lançamento nº {id}", nunca a descrição clínica | P3 |
| D16 | Destino da SumUp e de `usuario_pagamento_config` | Remover adaptador, rota e tabela **só no P4** (migration numerada na hora). A SumUp nunca entrou em operação (item 22.2, 11/11/2026): não há cobrança pendente a zerar. Até lá o código da SumUp segue intacto | P4 |
| D17 | Falha de rede na reconsulta de status durante o webhook | Gravar o evento com erro, responder 200 (evita pausar a fila do Asaas — confirmar A12) e permitir reprocesso pela reconsulta de "Limpar cobrança" | P3 |
| D18 | Escolha do emissor na emissão | Uma credencial ativa → automática; duas → escolha obrigatória (PF/PJ) no formulário, sem padrão silencioso; nenhuma → emissão indisponível | P3 |
| D19 | Empresa de pagamento sem adaptador implementado | Campo `provedor` restrito aos adaptadores implementados (`CHECK IN ('asaas')`); provedor novo = migration + adaptador | P1 |
| D20 | Qual PJ pode ser titular | Qualquer PJ **ativa** do administrador (`pessoas_juridicas.usuario_id`), por FK explícita — sem depender de `usuarios.pj_ativa_id` | P1 |
| D21 | Regra de envio | Cria a cobrança se **ao menos um** canal estiver disponível e envia por **todos** os disponíveis; sem nenhum canal, bloqueia **antes** de criar a cobrança no Asaas | P3 |
| D22 | Modo de envio do e-mail | Direto pela Brevo, depois do `COMMIT`, sem fila nova; falha registrada em `cobranca_envios`, sem retry automático. "Reenviar por canal" fica para prompt futuro | P3 |
| D23 | Remetente e conteúdo do e-mail | Nome do remetente = emissor (nome da PF ou nome fantasia da PJ); endereço = remetente verificado da config Brevo. Corpo Jinja2 com nome, valor, vencimento e botão `/pagamentos/r/{token}`, sem dado clínico | P3 |
| D24 | Nome do emissor no corpo do template WhatsApp | Não alterar o template `envio_cobranca` (evita nova aprovação da Meta); reavaliar depois | P3 |
| D25 | Rota `POST /financeiro/transacoes/{id}/cobranca-whatsapp` | Manter o path (preservação de rotas, `CLAUDE.md`); mudar só rótulo e comportamento (multicanal) | P3 |

**Decisão de processo a submeter junto (DP1):** estratégia de branch — recomendação: **uma branch e
uma PR por prompt, mescladas em ordem P1 → P4**, cada PR deixando o sistema íntegro (P1 e P2 são
aditivos; a troca de fato acontece no P3; a remoção no P4). Alternativa: uma branch única reaproveitada
(protocolo §6), com PR grande no fim.

---

## 5. Estrutura dos prompts a gerar

A sequência é obrigatória (cada prompt depende do merge do anterior). Branches seguem
`docs/protocolo_branch_push_pr_prompts.md` §2 (sugestões abaixo). Lotes correspondem ao Anexo A §A5.

### P1 — `docs/prompt_pagamentos_asaas_p1_modelo_dados.md`
- **Branch:** `feat/pagamentos-asaas-modelo-dados`
- **Lotes:** 1 (docs: especificação, este plano e o checklist do §6), 2 (migration 094), 3 (migration 095 e
  mesclagem de cadastros), 4 (repositórios). O próprio prompt vai antes, em commit isolado.
- **Não toca:** nenhum fluxo em uso; SumUp continua funcionando.
- **Suíte completa** obrigatória nos lotes 2 e 3 (tocam `app/migrations/`, regra T6).
- **Decisões necessárias:** D19, D20, DP1.

### P2 — `docs/prompt_pagamentos_asaas_p2_gateway_cadastro.md`
- **Branch:** `feat/pagamentos-asaas-gateway-cadastro`
- **Lotes:** 5 (adaptador `AsaasGateway` + fábrica por credencial), 6 (serviço de cadastro de
  empresas/credenciais + registro de webhook), 9 (tela de cadastro, lista gerenciável).
- **Não toca:** emissão e webhook em uso (continuam SumUp).
- **Decisões necessárias:** D10, D14.

### P3 — em dois prompts (item 22.6)

Com as exigências das conferências do P1 e do P2, o P3 passaria de 5 lotes de código; pela regra 8 do §2 ele foi
dividido em 06/12/2026, sem comprimir lotes. Cada parte tem a sua branch e a sua PR.

- **Parte 1 — `docs/prompt_pagamentos_asaas_p3_parte1_webhook_cadastro.md`**, branch
  `feat/pagamentos-asaas-webhook-credencial`. Lotes: ajustes do cadastro (token do webhook gravado antes da chamada
  ao Asaas e reusado; troca de chave confere o ambiente e desliga a credencial ativa) e 8 (webhook por credencial).
  Não toca a emissão em uso. Decisões: D12, D13, D17.
- **Parte 2 — `docs/prompt_pagamentos_asaas_p3_parte2_emissao_multicanal.md`**, branch
  `feat/pagamentos-asaas-emissao-multicanal`, depois do merge da parte 1. Lotes: 7 (emissão multicanal + limpar
  cobrança) e 10 (tela de emissão + template de e-mail + §7 de `padroes_canonicos.md`). Decisões: D11, D15, D18,
  D21–D25.
- **Efeito:** a emissão passa a usar Asaas na parte 2; a rota de webhook SumUp **permanece** até o P4.

### P4 — `docs/prompt_pagamentos_asaas_p4_remocao_sumup_homologacao.md`
- **Branch:** `chore/pagamentos-remocao-sumup`
- **Lotes (como gerado em 07/12/2026, item 22.7):** docs e roteiro de homologação; testes do tratamento do
  pagamento levados para o webhook do Asaas; 11 (remoção da SumUp: adaptador, fábrica, serviço e tela de
  configuração, rota e testes); migration 096 com `DROP` de `usuario_pagamento_config`; interruptor da cobrança por
  servidor (`QUION_COBRANCA_HABILITADA`, decisão de Augusto de 07/12/2026). O lote 12 virou
  `docs/runbook_homologacao_pagamentos_asaas_sandbox.md`, cuja execução é operacional de Augusto, no servidor de
  homologação, depois da versão que leva este prompt.
- **Pré-condição:** nenhuma de dados. A SumUp nunca entrou em operação (item 22.2); o P4 depende só do merge do P3.
- **Decisões necessárias:** D16.

---

## 6. Checklist de qualidade de cada prompt (a Cowork só entrega o prompt com todos os itens ✔)

- [ ] Estrutura do prompt canônico da Cowork: Gate de execução (estado do repositório, `HEAD` e âncoras
  `arquivo:linha` conferidos antes de editar; branch criada antes do primeiro commit), Contexto, Arquivos de
  referência, Diagnóstico (cada `arquivo:linha` reconferido na base do prompt; decisões com a data da
  confirmação), Plano em lotes, Guardrails, Relatório final e Critérios de aceite.
- [ ] **Preâmbulo vinculante** de `docs/padroes_canonicos.md` §4, literal.
- [ ] Cada lote com escopo, arquivos, testes afetados e suíte completa pela regra **T6** vigente do `CLAUDE.md`
  (listados no próprio lote), `check_conformance.py` saída 0 e commit convencional no formato do `CLAUDE.md`
  (aspas simples e a linha `Assisted-by: Claude Code`).
- [ ] **T7** explícito nos lotes com ramificação real: testes escritos antes, com o tipo de falha esperado ditado
  por grupo de testes conforme a lista da T7 vigente do `CLAUDE.md` (nunca erro de coleta). Este checklist remete
  ao `CLAUDE.md` em vez de copiar as regras, para não ficar desatualizado (item 22.11).
- [ ] Testes só com fixtures canônicas (`db_conn`, `client`, `client_autenticado`,
  `criar_usuario_com_papel`), `httpx.MockTransport` para Asaas e Brevo, sem rede, sem `sleep` (T1–T5).
- [ ] Migrations: numeração reconfirmada no instante da execução; recriação de tabela quando mudar
  `CHECK` (padrão 058/063); nenhuma migration insere em `pessoas`/`usuarios`; teste
  `tests/test_migration_0NN.py`.
- [ ] Regras de julgamento citadas onde se aplicam: §6 (handlers `async` só com `await` real;
  nenhum I/O síncrono no event loop), §7 (verificação prévia de template — ver achado F6 no §7
  deste documento), §9 (emissor × administrador × usuário que age são identidades distintas — ver
  Anexo A §A3).
- [ ] UI: `docs/design_system.md`, `docs/template_architecture.md`, `docs/js_architecture.md`;
  telas de lista seguem CR* e L1–L4; preservar `hx-*`, IDs e `name`s existentes.
- [ ] Segurança: credenciais cifradas (Fernet de `QUION_PAGAMENTOS_FERNET_KEY`), nunca em log,
  resposta HTTP ou auditoria em texto puro; comparação de token com `secrets.compare_digest`; URL de
  webhook com identificador aleatório (nunca id sequencial); 404 idêntico no redirecionador.
- [ ] Arquivos críticos intocados: `app/database.py`, `app/sync/paths_frozen.py`,
  `app/whatsapp/dispatcher.py`.
- [ ] Encerramento pelo protocolo de branch/push/Draft PR; o `docs/prompt_*.md` vai em commit isolado no
  início da execução, como manda o `CLAUDE.md`, e nunca fica `??`.
- [ ] Guardrails: sem bump/tag/CHANGELOG; escopo mínimo do prompt; em ambiguidade real de API
  externa, **parar e perguntar**; sinalização coevolutiva no relatório final.

---

## 7. Achados coevolutivos já conhecidos (levar ao relatório de Augusto)

| # | Achado | Evidência | Encaminhamento sugerido |
|---|---|---|---|
| F1 | Nova emissão sobrescreve cobrança ativa: `emitir_cobranca_whatsapp()` só checa `status='pendente'`, não `gateway_cobranca_id`; a cobrança anterior segue pagável no gateway e fica sem vínculo | `app/services/pagamentos_cobranca.py:21-105` | Corrigir no P3 (Lote 7) |
| F2 | `SumUpGateway` ignora `ambiente` (URL de produção fixa); a opção sandbox da tela nunca funcionou | `app/services/pagamentos/sumup.py:10` | Resolvido pelo desenho Asaas (P2); remoção no P4 |
| F3 | Clientes `LazyAsyncClient` da SumUp e da Brevo não são fechados no encerramento; só o do WhatsApp é | `app/main.py` (encerramento) | Brevo e SumUp já são fechados; o P2 acrescenta o do Asaas (item 22.5) |
| F4 | `validar_cpf` duplicada | `app/utils.py:210`, `app/schemas/pessoas/__init__.py:13` | Prompt futuro (regras A3/A4); o P3 usa uma das duas sem criar terceira |
| F5 | Especificação §3 descreve `interpretar_webhook()` e `obter_gateway(usuario_id, conn)`, inexistentes | `docs/especificacao_integracao_pagamentos_whatsapp.md:93,96` | Corrigir na Fase F |
| F6 | **Divergência de padrão canônico:** `padroes_canonicos.md` §7 manda ocultar o botão quando não há template WhatsApp aprovado; com envio multicanal, a ação continua válida só por e-mail | `docs/padroes_canonicos.md` §7 | Decidir com Augusto a redação: botão visível se **algum** canal estiver disponível; aviso `.alert` por canal indisponível; nunca reportar sucesso de WhatsApp sem enfileiramento. Feito na parte 2 do P3 (item 22.6): §7 de `docs/padroes_canonicos.md`, "Envio por mais de um canal" |
| F7 | Rota de webhook SumUp ativa sem nenhum consumidor após o P3 | `app/routers/pagamentos_webhook.py:27` | Remover no P4 |

---

## Anexo A — Insumo técnico (plano revisado da investigação de origem)

### A1. Situação atual confirmada (26/09/2026, `8ca4a41`)

- Fase 1 SumUp implementada: interface `BasePaymentGateway` (`app/services/pagamentos/base.py`),
  adaptador `SumUpGateway` (`sumup.py`), fábrica `obter_gateway(conn)` sem parâmetro de credencial
  (`__init__.py`), emissão (`pagamentos_cobranca.py`), webhook (`pagamentos_webhook.py` + router),
  configuração (`pagamentos_config.py`, `repositories/pagamentos.py:1-50`, com `'sumup'` fixo em 3
  consultas), migrations 062–065.
- Reaproveitável sem mudança: `dar_baixa()` (FIN-01), `obter_usuario_sistema()`,
  `mensageria.enfileirar()`, `montar_componentes_finalidade(botao_url=...)`, redirecionador
  `/pagamentos/r/{token}`, `BrevoEmailGateway.enviar(destinatario_email, destinatario_nome, assunto,
  corpo_texto, corpo_html)` (`app/services/email/`), criptografia Fernet por domínio.
- O botão CTA do template `envio_cobranca` usa o **token do QiON** como sufixo — trocar de gateway
  não exige nova aprovação da Meta.
- Identidades já modeladas: PF do administrador = `usuarios.pessoa_id`; PJs =
  `pessoas_juridicas` (n por usuário, migration 045, `cnpj NOT NULL UNIQUE`).
- Dados do pagador: `pessoas.cpf` e `pessoas.email` opcionais (migrations 018 e 024).
- Não existe fila de e-mail; a Brevo é chamada de forma direta (`app/services/identity.py`).
- Rota de emissão: `app/routers/financeiro.py:1134`; bloco de UI:
  `app/templates/financeiro/transacoes/detalhe.html:75-93`.

### A2. Modelo de dados proposto

```
-- Migration 069
pagamento_empresas
  id, nome, cnpj, provedor CHECK IN ('asaas'), site, observacoes, ativo, criado_em, atualizado_em

pagamento_credenciais
  id, empresa_id FK, usuario_id FK,
  titular_tipo CHECK IN ('pf','pj'),
  pessoa_juridica_id FK NULL,          -- CHECK: 'pj' exige o id; 'pf' exige NULL
  api_key_cifrada, webhook_token_cifrado,
  webhook_id_publico UNIQUE,           -- aleatório, usado na URL do webhook
  gateway_webhook_id,                  -- id do webhook registrado na conta Asaas
  ambiente CHECK IN ('sandbox','producao'), ativo, criado_em, atualizado_em
  UNIQUE INDEX (usuario_id, titular_tipo) WHERE ativo = 1     -- regra "1 PF + 1 PJ"

-- Migration 070
transacoes_financeiras  + pagamento_credencial_id FK NULL, + emissor_tipo TEXT NULL
pessoa_gateway_clientes (pessoa_id FK, credencial_id FK, cliente_id,
                         UNIQUE(pessoa_id, credencial_id))  -- id de cliente vale por conta
pagamento_webhook_eventos + credencial_id, + evento_id  (UNIQUE parcial para deduplicar)
cobranca_envios (id, transacao_id FK, canal CHECK IN ('whatsapp','email'),
                 status CHECK IN ('enviado','enfileirado','indisponivel','falhou'),
                 detalhe, mensagem_ref, criado_em)

-- Migration 071 (P4, depois da Fase D)
DROP TABLE usuario_pagamento_config
```

Webhook por credencial: `POST /api/v1/webhooks/pagamentos/asaas/{webhook_id_publico}` — com duas
contas ativas, possivelmente do mesmo provedor, a URL identifica qual token validar.

### A3. Fluxos

**Identidades (padrões canônicos §9):** três fontes distintas que as funções nunca podem fundir num
único `usuario_id`: (a) **administrador vigente** — dono das credenciais; (b) **emissor** — PF ou
PJ titular da credencial usada na cobrança; (c) **usuário que age** — quem clicou (auditoria).

**Emissão — `emitir_cobranca(transacao_id, emissor_tipo, usuario_id, conn)`:**
1. Validações atuais (receita, `pendente`, pagador) + **bloqueio se já houver cobrança ativa** (F1).
2. Resolver a credencial ativa do `emissor_tipo` (D18). Nenhuma → erro.
3. Verificar os canais **antes** de criar a cobrança: WhatsApp = config ativa + template aprovado
   (`buscar_template_por_finalidade`) + telefone E.164 válido; e-mail = config Brevo ativa +
   `pessoas.email`. Nenhum → erro sem tocar no Asaas (D21).
4. Validar CPF (D11); garantir cliente no Asaas na conta do emissor (`pessoa_gateway_clientes`).
5. Criar a cobrança: `billingType=UNDEFINED`, `externalReference=id` (desde o item 25.3, o id com um sufixo único por tentativa), `dueDate = max(hoje,
   vencimento)`, descrição genérica (D15), notificações do Asaas desligadas (A10).
6. `BEGIN IMMEDIATE`: reler estado; gravar credencial, emissor, ids, link e token; enfileirar
   WhatsApp se disponível; gravar `cobranca_envios`; auditoria; `COMMIT`.
7. Depois do `COMMIT`: e-mail pela Brevo com o mesmo link `/pagamentos/r/{token}` (D22/D23);
   registrar o resultado em `cobranca_envios`. Falha no e-mail não desfaz a cobrança.
8. Retornar o resumo por canal para a UI.

**Token do botão CTA (consideração 3):** token → transação → `pagamento_credencial_id` → link da
cobrança criada **na conta do emissor**. Webhook, consulta e cancelamento usam sempre as
credenciais dessa credencial, nunca "a ativa agora".

**Webhook:** credencial por `webhook_id_publico` → `asaas-access-token` com `compare_digest` →
cifrar e gravar evento (dedup por `evento_id`) → transação por (credencial, id da cobrança) →
reconsulta `GET /v3/payments/{id}` → D12 → `dar_baixa(origem='webhook',
usuario_id=obter_usuario_sistema(conn))` → 200 (D17).

**Limpar cobrança:** consultar e cancelar (`DELETE /v3/payments/{id}`) na conta do emissor; se
`RECEIVED`/`CONFIRMED`, dar baixa em vez de limpar; depois zerar os campos. Só então nova emissão
(inclusive com o outro emissor).

### A4. Arquivos impactados

| Área | Arquivos |
|---|---|
| Migrations | `069_*.sql`, `070_*.sql`, `071_*.sql` + `tests/test_migration_069.py`, `_070`, `_071` |
| Repositórios | `app/repositories/pagamentos.py` (+ `tests/repositories/test_pagamentos.py`) |
| Gateway | `app/services/pagamentos/{asaas,base,__init__,exceptions}.py`; remoção de `sumup.py` no P4 |
| Serviços | `pagamentos_config.py` (reescrito para empresas/credenciais), `pagamentos_cobranca.py`, `pagamentos_webhook.py` |
| Routers | `app/routers/pagamentos_webhook.py`, `app/routers/identity.py:414-472`, `app/routers/financeiro.py:1134-1180` |
| Templates | `identity/pagamentos_config.html` (vira lista + formulários), `identity/configuracoes.html:75-83`, `financeiro/transacoes/detalhe.html:75-93`, novo `email/cobranca.html` |
| Lifespan | `app/main.py:116-118` (fechar clientes HTTP — F3; toca `app/main.py` → suíte completa) |
| Testes | `tests/services/test_pagamentos*.py`, `tests/routers/test_pagamentos_*.py`, `tests/routers/test_financeiro.py:950-1030` |
| Docs | especificação, `README.md:90,242`, `docs/manual_configuracao.md:27`, `docs/runbook_deploy_multicliente.md:193-199`, `docs/runbook_deploy_multicliente_vultr.md:171`, `docs/runbook_deploy_producao_beta.md:253`, `.env.example:97-104`, `docs/padroes_canonicos.md` §7 (F6) |

### A5. Lotes e esforço

| Lote | Prompt | Escopo | Esforço |
|---|---|---|---|
| 0 | Cowork | Fases A–E deste documento | 1 d |
| 1 | P1 | Especificação atualizada + este plano + prompt (docs; dispensa pytest) | 1 d (redação pela Cowork na Fase F) |
| 2 | P1 | Migration 069 — empresas e credenciais (CHECKs, índice parcial PF/PJ). Suíte completa | 1 d |
| 3 | P1 | Migration 070 — vínculo transação/emissor, clientes por credencial, eventos, `cobranca_envios`. Suíte completa | 1 d |
| 4 | P1 | Repositórios: CRUD empresas/credenciais (`normalize()`, BR*), `buscar_credencial_ativa(usuario_id, titular_tipo)`, `buscar_por_webhook_id_publico`, clientes, dedup, envios | 1,5 d |
| 5 | P2 | `AsaasGateway` (URL por ambiente, `garantir_cliente`, `gerar_cobranca`, `consultar_status`, `cancelar_cobranca`, `registrar_webhook`, `verificar_token_webhook`), `BasePaymentGateway` ampliada, fábrica `obter_gateway(credencial)`, fechamento de clientes (F3) | 2 d |
| 6 | P2 | Serviço de cadastro: só administrador, cifragem, titularidade (PJ do admin), ativação 1 PF + 1 PJ, token e registro de webhook (D14), auditoria | 1,5 d |
| 9 | P2 | Tela de empresas e credenciais (CR*, L1–L4) | 2 d |
| 7 | P3 | Emissão multicanal (A3), bloqueio F1, template de e-mail, limpar cobrança cancelando no emissor | 2,5 d |
| 8 | P3 | Webhook por credencial (A3, D12/D17) | 1,5 d |
| 10 | P3 | Tela de emissão (D18, canais disponíveis, resultado por canal), router (D25), ajuste §7 (F6) | 1 d |
| 11 | P4 | Remoção SumUp + migration 071 + docs/runbooks | 1 d |
| 12 | P4 | Consolidação (suíte completa `-n auto`) + roteiro de homologação sandbox: emissor PF/PJ × canais {ambos, só e-mail, só WhatsApp, nenhum} × webhook pago/vencido | 1,5 d + prazos externos |

**Total:** cerca de 19 dias-pessoa (faixa 17–23), incluindo 1–2 dias da Cowork nas fases A–F.
Caminho crítico: 5 → 7 → 8. Fora da estimativa: KYC de duas contas Asaas por clínica (PF e PJ) e
verificação do domínio remetente na Brevo.

### A6. Riscos

| # | Risco | Mitigação |
|---|---|---|
| R1 | Pessoas sem CPF bloqueiam a emissão; sem e-mail recebem só WhatsApp | Medir na Fase D; D11 |
| R2 | LGPD: Asaas recebe nome, CPF, telefone e e-mail do paciente; e-mail trafega pela Brevo | Base legal no Anexo III do contrato (§III.3); Asaas e Brevo contratados pela clínica, não suboperadores do QiON (Cláusula 7.6); aviso de privacidade de cada clínica com o texto-modelo do §III.11; D15 e D23 evitam dado de saúde |
| R3 | Pausa da fila de webhooks do Asaas (duas filas por clínica) | D17; runbook ensina a reativar |
| R4 | E-mail sem garantia de entrega (sem fila) | Registro em `cobranca_envios`; reenvio em prompt futuro (D22) |
| R5 | Padrão "administrador vigente" supõe administrador único | Medir na Fase D; registrar a limitação na especificação |
| R6 | Fatos da API Asaas não confirmados na origem | Fase C obrigatória; prompts mandam parar em divergência |

---

## Anexo B — Fatos externos a confirmar (Fase C)

### Asaas (documentação oficial: `docs.asaas.com`)

| # | Hipótese | Por que importa |
|---|---|---|
| A1 | Autenticação por header `access_token` com a chave da conta | Adaptador |
| A2 | `User-Agent` obrigatório para contas recentes | Requisição rejeitada sem ele |
| A3 | URLs: produção `https://api.asaas.com/v3`; sandbox `https://api-sandbox.asaas.com/v3` | Campo `ambiente` |
| A4 | Cliente obrigatório para cobrança (`POST /v3/customers`), com `cpfCnpj` exigido | D11 |
| A5 | Busca de cliente por `cpfCnpj` (`GET /v3/customers?cpfCnpj=`) | Evitar cliente duplicado quando o mapeamento local não existe |
| A6 | `POST /v3/payments` com `billingType=UNDEFINED` devolve `invoiceUrl` que oferece PIX, boleto e cartão | D10 |
| A7 | `dueDate` obrigatório e não aceita data passada | Regra `max(hoje, vencimento)` |
| A8 | `externalReference` livre na cobrança | Correlação com a transação |
| A9 | `DELETE /v3/payments/{id}` cancela cobrança pendente | Limpar cobrança |
| A10 | Desligar notificações do Asaas ao cliente (`notificationDisabled` no cliente ou equivalente) | Evitar comunicação duplicada |
| A11 | Webhook autenticado por header `asaas-access-token` com token definido no cadastro; regras do token (tamanho, caracteres) | D14, verificação |
| A12 | Fila de webhooks pausada após N respostas não-2xx consecutivas; como reativar | D17, runbook |
| A13 | Payload com `id` de evento (`evt_…`), `event` e objeto `payment` (`id`, `status`, `billingType`, `externalReference`) | Dedup e mapeamento |
| A14 | Lista de status de `payment` (`PENDING`, `CONFIRMED`, `RECEIVED`, `RECEIVED_IN_CASH`, `OVERDUE`, `REFUNDED`, `CHARGEBACK_*`…) e de eventos (`PAYMENT_*`) | D12, D13 |
| A15 | Registro de webhook via API (`POST /v3/webhooks`) com URL, eventos, e-mail e `authToken` | D14 |
| A16 | Sandbox permite simular confirmação de pagamento | Homologação do Lote 12 |

### Brevo

| # | Hipótese | Por que importa |
|---|---|---|
| B1 | `POST /v3/smtp/email` aceita `sender.name` diferente por envio com o mesmo `sender.email` verificado | D23 |
| B2 | Limites de envio do plano da conta Brevo em uso | R4 |
| B3 | Resposta traz `messageId` utilizável como `mensagem_ref` | `cobranca_envios` |

---

## Anexo C — Afirmações a verificar no código (Fase B)

| # | Afirmação | Onde conferir |
|---|---|---|
| C1 | Última migration é `068_implantacao_lotes_progresso.sql` | `ls app/migrations` |
| C2 | `usuario_pagamento_config` tem `CHECK (gateway_nome IN ('sumup'))` e `UNIQUE (usuario_id, gateway_nome)` | `app/migrations/063_pagamentos_config_gateway.sql` |
| C3 | `'sumup'` fixo em `buscar_config_gateway_por_usuario`, `buscar_config_gateway_ativa`, `criar_config_gateway`, `atualizar_config_gateway` | `app/repositories/pagamentos.py:1-50` |
| C4 | `obter_gateway(conn)` instancia sempre `SumUpGateway` a partir do administrador vigente | `app/services/pagamentos/__init__.py` |
| C5 | Emissão não bloqueia nova emissão com cobrança ativa (F1) | `app/services/pagamentos_cobranca.py:21-105` |
| C6 | Emissão falha sem telefone ou sem template — sem canal alternativo | `app/services/pagamentos_cobranca.py:35-48` |
| C7 | Webhook responde 502 quando a reconsulta falha | `app/services/pagamentos_webhook.py:60-66` |
| C8 | `pagamento_webhook_eventos` sem `evento_id` | `app/migrations/064_pagamento_webhook_eventos.sql` |
| C9 | Brevo: `obter_gateway_email(conn, client=None)` e `enviar(...)` com a assinatura citada; sem fila de e-mail | `app/services/email/__init__.py`, `base.py`, `brevo.py`; `grep -rn "fila" app/migrations` |
| C10 | `usuarios.pessoa_id NOT NULL`; `pessoas_juridicas` n por usuário com `usuarios.pj_ativa_id` | `app/migrations/001_identity.sql`, `045_multiplas_pessoas_juridicas.sql` |
| C11 | `pessoas.cpf` e `pessoas.email` opcionais | migrations 018, 024, 030 |
| C12 | Template `envio_cobranca`: 3 variáveis de BODY; URL do botão fora da contagem, como sufixo do token | `app/whatsapp/finalidades.py:72-75, 121` |
| C13 | Rotas: emissão `financeiro.py:1134`, limpar `:1163`, config `identity.py:414-472`, webhook `pagamentos_webhook.py:27` | arquivos citados |
| C14 | `transacoes_financeiras` sem coluna de emissor/credencial | `app/migrations/054_financeiro.sql:71-101`, `062_*.sql` |
| C15 | Encerramento fecha só o cliente HTTP do WhatsApp (F3) | `app/main.py:116-118` |
| C16 | Nenhum verificador em `scripts/` nem artefato em `deploy/`/`.github/` referencia SumUp ou pagamentos | `grep -rli "sumup\|pagamento" scripts deploy .github` |
| C17 | Não existe tabela nem tela de "empresas de pagamento" | `grep -rn "pagamento_empresa" app` |
