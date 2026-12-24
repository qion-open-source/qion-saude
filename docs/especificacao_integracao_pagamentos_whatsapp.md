# Especificação — Integração QiON × Cobrança via WhatsApp com Link de Pagamento

**Status:** a Fase 1 (SumUp), que nunca teve uso real, saiu do código no P4 (item 22.7) e o que este documento diz dela fica como histórico; desde 26/09/2026 o gateway é o Asaas, com emissor PF ou PJ e envio por WhatsApp e e-mail (decisões em §0.2, 11/11/2026)
**Substitui:** documento de referência `integracao_meio_cobranca.md` (anexado por Augusto em 02/09/2026)
**Autor da revisão:** auditoria técnica assistida, cruzada contra o código real do repositório (`C:\Dev\qion`, v1.52.1) em 02/09/2026
**Convenção de nome:** segue `especificacao_<modulo>.md`, ao lado de `especificacao_financeiro.md` e `especificacao_template_whatsapp.md`

---

## 0. Decisões de Fase 0 (confirmadas por Augusto em 02/09/2026)

| # | Decisão | Impacto no documento |
|---|---|---|
| D1 | Botão **CTA URL dinâmico** no template Meta (não link em texto simples) | Fecha L7. O componente do template passa a incluir um botão com variável de URL; `template_params` ganha o valor da URL do checkout em vez de (ou além de) um texto com o link colado |
| D2 | Template submetido à Meta na categoria **UTILITY** | Fecha L6. Ação imediata: submeter para aprovação assim que o template estiver redigido — aprovação pode levar dias, não é instantânea |
| D3 | Ator sistêmico: **Opção 1 refinada** — parâmetro `origem="webhook"` **+** `usuario_id=SYSTEM_USER_ID` (não `None`) | Refina §7. Mantém `usuario_id` sempre preenchido (evita zonas cinzentas de exibição/FK em telas que já assumem um usuário), mas ainda propaga `origem` explicitamente para `log_auditoria`. Exige provisionar `SYSTEM_USER_ID` — um usuário técnico real no banco (sem login possível) — como parte da Fase 1, não apenas um parâmetro de código |
| D4 | Numeração da migration confirmada: última é `061_paciente_anexos.sql` → próxima é **`062`** | Fecha E2 nesta rodada; ainda assim, reconfirmar no instante da execução caso outra migration seja criada por outro lote nesse meio-tempo |
| D5 | Teste local de webhook: **reaproveitar o túnel existente** (`app/whatsapp/tunnel.py`) | Fecha L11. Não cria um segundo mecanismo de túnel — estende o já usado pelo webhook do WhatsApp **Superada em 25/09/2026 (item 19.22):** o túnel foi removido; o teste de webhook usa a instância publicada. |
| D6 | **Gateway piloto trocado de Asaas para SumUp** (`https://developer.sumup.com/api`) | Reabre e corrige boa parte de §3–§9 — ver §0.1 abaixo. Todas as seções seguintes já refletem SumUp, não Asaas. **Superada em 26/09/2026:** a API da SumUp foi descontinuada e o gateway passa a ser o Asaas (§0.2) |

### 0.1 Correção de arquitetura decorrente da troca para SumUp

A troca de gateway não foi uma simples substituição de nome — a API da SumUp funciona de um jeito estruturalmente diferente do que o documento original (pensado em torno da Asaas) presumia, e isso muda partes reais do desenho, verificadas na documentação oficial (`developer.sumup.com`) em 02/09/2026:

- **Cobertura Brasil confirmada**: SumUp suporta PIX (com QR Code), Boleto e cartão (incluindo Elo) no Brasil, além de Apple Pay — o valor original ("um único link, o paciente escolhe a forma") se mantém. O link é o campo `hosted_checkout_url` retornado na criação do checkout.
- **Webhook "magro" — muda o fluxo de confirmação inteiro**: o payload do webhook da SumUp é só `{"event_type": "CHECKOUT_STATUS_CHANGED", "id": "<id-do-checkout>"}` — **não vem o status novo**. Isso é diferente do que o documento original presumia (payload rico tipo Asaas, com o status embutido). O handler precisa, depois de validar a assinatura, **buscar o status atual via `GET /v0.1/checkouts/{id}`** autenticado com a API key da própria clínica — o webhook é só um aviso de "algo mudou", nunca a fonte da verdade.
- **Assinatura de webhook real confirmada**: HMAC-SHA256 no header `x-payload-signature`, contra um segredo compartilhado — SumUp assina, ao contrário do que uma leitura superficial de outra página da própria documentação sugeria; a construção exata (o que exatamente entra no hash — corpo bruto, ou corpo + algo mais) precisa ser confirmada contra um exemplo de código/SDK oficial no momento da implementação, não presumida.
- **Idempotência fica mais simples, não mais complexa**: como o handler sempre busca o status atual em vez de confiar no payload, um webhook duplicado é inofensivo por construção — `dar_baixa()` já rejeita transação que não está `pendente` (guarda `FIN-01` existente). A Migration C do desenho original (tabela de deduplicação por `evento_id`) deixa de ser necessária como trava de correção — o payload da SumUp nem tem um `evento_id` de verdade para deduplicar (só o id do checkout, repetido a cada notificação). Mantida só como log leve de auditoria/depuração, não como constraint de integridade.
- **Estorno não é automatizável com o que foi confirmado até aqui**: os 4 status de um checkout SumUp são só `PENDING`/`PAID`/`FAILED`/`EXPIRED` — não existe um status de checkout tipo `REFUNDED`/`CHARGEBACK` retornado por webhook. Reembolso na SumUp é uma ação de saída (`POST` num endpoint de reembolso de transação), iniciada pelo QiON, não um evento que chega. **`estornar_automatico()` (§7 da versão anterior) fica sem gatilho confirmado** — o estorno continua sendo o `estornar()` humano de sempre (usuário logado, `papel="administrador"`), que na Fase 2 passa a também chamar a API de reembolso da SumUp como efeito colateral. Se a SumUp expuser um evento de disputa/chargeback no futuro (a documentação avisa que "novos eventos podem ser introduzidos a qualquer momento"), essa automação pode ser revisitada — não antes de confirmar que o evento existe de verdade.
- **`checkout_reference`**: campo de até 90 caracteres que a própria SumUp expõe para correlação — usar para guardar o `id` da `transacao_financeira` do QiON diretamente na criação do checkout, o que simplifica a busca por `gateway_cobranca_id` no passo 3 do fluxo de webhook.

### 0.2 Troca da SumUp pelo Asaas (decisões de Augusto, 11/11/2026)

A SumUp descontinuou a API de forma unilateral em 26/09/2026. O plano
`docs/plano_acao_substituicao_gateway_asaas_multiemissor.md` (PR #51) leva a cobrança para o Asaas, com até uma
credencial de pessoa física (PF) e uma de pessoa jurídica (PJ) ativas por administrador e envio por WhatsApp e por
e-mail (Brevo). Os fatos da API do Asaas e da Brevo foram conferidos na documentação oficial em 11/11/2026
(`docs.asaas.com`, `developers.brevo.com`); os que mudaram decisões estão na tabela. São quatro prompts, nesta ordem:
P1 (modelo de dados), P2 (adaptador do Asaas e cadastro), P3 (emissão por vários canais e webhook) e P4 (remoção da
SumUp e homologação). §3–§12 descrevem a Fase 1 (SumUp), em uso até o P3; cada prompt atualiza a seção que muda.

| # | Decisão (11/11/2026) | Prompt |
|---|---|---|
| D10 | Cobrança avulsa (`/v3/payments`) com `billingType=UNDEFINED`: o pagador escolhe Pix, boleto ou cartão na fatura (`invoiceUrl`). O link de pagamento reutilizável não é usado | P2 |
| D11 | Pagador sem CPF: a emissão é bloqueada com mensagem clara (o Asaas exige `cpfCnpj` no cliente) | P3 |
| D12 | Dá baixa quando o Asaas informa `RECEIVED`; `CONFIRMED` só dá baixa no cartão; dinheiro pela forma `RECEIVED_IN_CASH` (é `billingType`, não status). Pix em conta PF pode ficar em `CONFIRMED` até 72 h; `OVERDUE` e `PENDING` só atualizam `gateway_status_bruto` | P3 |
| D13 | Estorno e chargeback só ficam registrados (`gateway_status_bruto` e log); estorno automático é prompt futuro | P3 |
| D14 | Webhook registrado pela API ao ativar a credencial, com `authToken` gerado pelo QiON (obrigatório no Asaas, de 32 a 255 caracteres, enviado no header `asaas-access-token`) e URL própria da credencial; o registro manual no painel do Asaas fica como alternativa | P2 |
| D15 | Descrição enviada ao Asaas genérica ("Serviços — lançamento nº {id}"), nunca a descrição clínica | P3 |
| D16 | Adaptador, rota e tabela da SumUp saem no P4; a SumUp nunca entrou em operação, então não há cobrança pendente a zerar | P4 |
| D17 | Falha na reconsulta durante o webhook: o evento fica gravado com erro e a resposta é 200 (o Asaas pausa a fila depois de 15 falhas seguidas); o reprocesso vem pela reconsulta de "Limpar cobrança" | P3 |
| D18 | Uma credencial ativa: emissor automático; duas: escolha obrigatória (PF ou PJ) na emissão; nenhuma: emissão indisponível | P3 |
| D19 | `provedor` só aceita adaptador implementado (`CHECK (provedor IN ('asaas'))`); provedor novo = migration + adaptador | P1 |
| D20 | A credencial PJ aponta, por chave estrangeira, para uma pessoa jurídica ativa do próprio administrador, sem depender de `usuarios.pj_ativa_id` | P1 (coluna) e P2 (conferência) |
| D21 | Cria a cobrança se ao menos um canal estiver disponível e envia por todos os disponíveis; sem canal, bloqueia antes de criar a cobrança no Asaas | P3 |
| D22 | E-mail direto pela Brevo, depois do `COMMIT`, sem fila nova; falha registrada em `cobranca_envios`, sem nova tentativa automática. Cada envio de e-mail também vai para a trilha de auditoria (canal, resultado e `messageId`; nunca o corpo nem a chave). A Brevo começa no plano gratuito | P3 |
| D23 | Nome do remetente = emissor (nome da PF ou nome fantasia da PJ); endereço = remetente verificado da configuração da Brevo. Corpo com nome, valor, vencimento e o botão `/pagamentos/r/{token}`, sem dado clínico | P3 |
| D24 | O template `envio_cobranca` do WhatsApp não muda (evita nova aprovação da Meta) | P3 |
| D25 | A rota `POST /financeiro/transacoes/{id}/cobranca-whatsapp` mantém o caminho; mudam o rótulo e o comportamento (vários canais) | P3 |
| DP1 | Uma branch e uma PR por prompt, mescladas em ordem P1 → P4; cada PR deixa o sistema íntegro (P1 e P2 só acrescentam, a troca acontece no P3 e a remoção no P4) | todos |

Modelo de dados do P1 (migrations 094 e 095): `pagamento_empresas` (empresas de pagamento); `pagamento_credenciais`
(credencial por titular, nasce inativa, no máximo uma PF e uma PJ ativas por usuário); o emissor no lançamento
(`transacoes_financeiras.pagamento_credencial_id` e `emissor_tipo`); `pessoa_gateway_clientes` (id do cliente de cada
pessoa na conta do emissor, apagado na mesclagem do cadastro que sai); `credencial_id` e `evento_id` em
`pagamento_webhook_eventos` (evento repetido recusado); e `cobranca_envios` (resultado do envio por canal).
`usuario_pagamento_config` (SumUp) foi removida no P4, pela migration 096.

---

## 1. Sumário executivo

O documento de referência acerta a decisão estrutural — arquitetura desacoplada via webhook, `Router → Service → Repository`, orquestrador interno em vez de hub de pagamentos de terceiros, Asaas como primeiro gateway — mas foi escrito sem consultar o código real do QiON. Como resultado, ele reinventa três coisas que já existem prontas e testadas (baixa de receita com proteção de idempotência, armazenamento cifrado de credenciais por usuário, trilha de auditoria com origem `webhook`), erra uma convenção mecânica (nome de migration com acento), e generaliza um mecanismo de assinatura (HMAC do corpo, no padrão da Meta) que não é como os gateways de pagamento brasileiros realmente assinam webhooks.

Esta versão corrige esses pontos, fecha 14 lacunas técnicas (idempotência, ciclo de vida completo do pagamento, ator sistêmico para ações automatizadas, template com botão de URL, política de opt-in/Meta, entre outras) e devolve o conteúdo como um plano de ação faseado, no formato de lotes executáveis que o projeto já usa (prompt → execução → `pytest` + `check_conformance.py` verde → commit).

**Atualização de 02/09/2026 (Fase 0 concluída):** Augusto tomou as 6 decisões bloqueantes, incluindo a troca do gateway piloto de Asaas para **SumUp** — ver §0 para as decisões e a correção de arquitetura que essa troca exigiu (o webhook da SumUp funciona de forma estruturalmente diferente do presumido para Asaas). §§3–12 já refletem SumUp; §§1–2 permanecem como registro histórico da auditoria ao documento de referência original.

---

## 2. Achados da auditoria ao documento de referência

### 2.1 Erros

| # | Achado | Evidência no código |
|---|---|---|
| E1 | Nome de migration com acentuação (`062_integração_pagamentos.sql`) quebra a convenção 100% ASCII observada nas 61 migrations existentes | `ls app/migrations/` — todas ASCII, ex. `058_finalidades_mensageria.sql` |
| E2 | Número de migration (`062`) presumido estaticamente; a regra do projeto é verificar a última numeração **no momento da execução** | última migration real hoje é `061_paciente_anexos.sql` — pode já ter mudado quando o lote rodar |
| E3 | Trata "baixa da receita" como lógica nova a escrever no handler do webhook | `app/services/financeiro.py:398` já tem `dar_baixa()` com `BEGIN IMMEDIATE`, dupla leitura anti-duplo-disparo (comentário `FIN-01`), geração automática de comissão (`_gerar_comissoes`) e auditoria — reimplementar duplica uma função crítica já testada |
| E4 | Assume um único mecanismo genérico de "assinatura HMAC/Token" para todos os gateways, por analogia ao webhook do WhatsApp | `app/whatsapp/webhook_handler.py::verificar_assinatura()` implementa o esquema **da Meta** (HMAC-SHA256 do corpo bruto, prefixo `sha256=`). **SumUp** (gateway piloto confirmado, ver §0) assina de forma diferente: HMAC-SHA256 no header `x-payload-signature`, contra um segredo compartilhado — real, mas com nome de header e construção próprios, não reaproveitáveis da Meta. Mercado Pago assina um **manifest** (`id`+`request-id`+`ts`) no header `x-signature`; Efí tipicamente depende de mTLS/allowlist de IP. Os mecanismos são incompatíveis entre si e com o padrão Meta — não dá para reaproveitar a função, só o *princípio* (falha fechado fora de ambiente de teste) |
| E5 | Apresenta `httpx` assíncrono como escolha nova a ser adotada | já está em `requirements.txt` (`httpx>=0.27.0`) e em uso em `app/whatsapp/api_client.py` — é reaproveitar um cliente existente, não decidir um novo |

### 2.2 Lacunas

| # | Lacuna | Por que importa |
|---|---|---|
| L1 | Sem chave de idempotência para eventos de webhook | Gateways reenviam eventos em timeout/erro 5xx. Sem um índice único por `(gateway_nome, evento_id)`, o mesmo evento pode gerar duas baixas ou dois estornos |
| L2 | Sem tratamento de eventos fora de ordem | Rede pode entregar `RECEIVED` antes de `PENDING`; o handler precisa ser idempotente por **estado alvo**, não por sequência |
| L3 | Ciclo de vida do pagamento incompleto | Doc só cobre `PENDING → RECEIVED`. Faltam: expiração do link, cancelamento pelo pagador, estorno/chargeback pós-pagamento, pagamento em duplicidade |
| L4 | Sem "ator sistêmico" para ações automatizadas | `estornar()` (`app/services/financeiro.py:481`) exige `papel == "administrador"` — um evento de webhook não tem usuário logado. `auditoria.registrar()` já aceita `usuario_id: int \| None` e `origem` já inclui `'webhook'` no CHECK (a tabela foi desenhada para isso), mas `dar_baixa()`/`estornar()` ainda não aceitam esse caminho |
| L5 | Sem definição de onde ficam as credenciais do gateway por cliente | O precedente correto já existe — `usuario_whatsapp_config` (migration 051): tabela por `usuario_id`, campos cifrados, sem uso de `.env`. A integração de pagamento deveria seguir exatamente esse padrão, não reinventar |
| L6 | Sem decisão sobre opt-in/categoria Meta para a nova finalidade | O WhatsApp do QiON já tem opt-in hard-block síncrono para `mensagem_livre` (v1.40.0). Mensagem de cobrança fora da janela de atendimento normalmente exige template Meta categoria **UTILITY** aprovado especificamente para esse fim — sujeito a revisão adicional da Meta, não é automático |
| L7 | Sem decisão sobre botão de URL dinâmico no template | Link colado como texto simples funciona, mas a prática recomendada da Meta para pagamento é um componente de botão **CTA URL** com variável — melhor taxa de conclusão, mas exige registrar um componente a mais no template e ajustar o formato de `template_params` |
| L8 | Não conecta ao mecanismo de retry já existente da fila | `mensagem_fila` já tem `tentativas`/`max_tentativas`/status `falhou` — falta decidir o que fazer com um link de cobrança já gerado no gateway se o envio do WhatsApp falhar todas as tentativas (link "órfão") |
| L9 | Sem cuidado explícito com ponto flutuante monetário | `transacoes_financeiras.valor` é `REAL` com helper de arredondamento `_arred()` já existente; valores vindos do gateway (geralmente em centavos/inteiro) precisam passar por conversão e nunca ser comparados por igualdade direta na reconciliação |
| L10 | Nenhuma estratégia de teste | O padrão canônico vinculante do projeto (regra T7) exige teste-antes-da-implementação em lotes que tocam services/repositories/routers com ramificação real; webhook não pode depender de rede real nos testes |
| L11 | Sem menção ao ambiente de desenvolvimento local | Doc restringe o recebimento de webhook "apenas ao VPS" mas não diz como testar antes do deploy. O módulo WhatsApp já resolve isso com túnel (`app/whatsapp/tunnel.py`) — decidir se ele é reaproveitado ou se o teste local usa apenas sandbox/mocks. **Superada em 25/09/2026 (item 19.22):** o túnel foi removido; ver D5. |
| L12 | Sem menção à trava de governança de versão | Regra vinculante do projeto: nenhum lote de implementação inclui bump de versão/CHANGELOG (`docs/prompt_governanca_versao.md` é ação exclusiva e independente do usuário) |
| L13 | Sem restrição explícita sobre `app/whatsapp/dispatcher.py` | É "arquivo crítico — não modificar sem instrução explícita" (`CLAUDE.md`). O plano deve usar apenas a API pública de enfileiramento (`repositories/mensageria.enfileirar()`), nunca tocar o worker |
| L14 | `wapp_templates.finalidade` tem CHECK fechado e índice único por finalidade | Migration 058 lista as 9 finalidades válidas em um `CHECK` e cria `uq_wapp_tpl_finalidade` (uma finalidade → no máximo um template ativo). Adicionar a 10ª finalidade exige **recriar a tabela** no mesmo padrão da migration 058 — o doc de referência trata isso como "registrar no `finalidades.py`", que é necessário mas não suficiente |

### 2.3 Sobreposições

| # | Sobreposição | Correção |
|---|---|---|
| O1 | "Recomendação de Primeiro Meio de Pagamento: Asaas" (seção numerada "1.") e "Opção A: Orquestrador Interno" (seção numerada "2.", reiniciando a numeração) repetem, em ordem invertida, a mesma decisão que o diagrama de abertura já implicava ("Payment Gateway Service / API Externa" já é agnóstico de fornecedor) | Uma única seção de decisão arquitetural, antes do detalhamento técnico — não depois |
| O2 | "Requisitos e Estrutura Técnica de Implantação" (corpo do doc) e "Resumo da Estratégia de Implantação" (fechamento) cobrem o mesmo escopo (dispatcher, finalidades) com nível de detalhe diferente | Resumo executivo no início, detalhamento técnico uma única vez no corpo |
| O3 | "Recomendações de Segurança e Conformidade Canônica" reafirma regras gerais do projeto (`httpx` assíncrono, `normalize()`, `log_auditoria`) como se fossem específicas desta feature, se sobrepondo ao passo 4 (que já cita `log_auditoria`) | Consolidar numa única seção de conformidade que referencia `CLAUDE.md` em vez de reafirmar regra geral |

---

## 3. Decisão arquitetural (mantida do documento de referência, com correção de ordem)

**Padrão Orquestrador Interno** — o QiON abstrai o gateway atrás de uma interface própria; não usa hub de terceiros (Yuno/Kushki/PagOS — inviável para o modelo descentralizado de conta PJ por clínica). O gateway em uso é o **Asaas**, com a conta de cada emissor (credencial por titular). A SumUp, primeira escolha (decisão D6, §0), saiu do código no P4 (item 22.7); outro gateway entraria sobre a mesma interface.

A interface `BasePaymentGateway` inclui `consultar_status()` como método de primeira classe, não opcional: o aviso do webhook não é fonte de verdade, e a cobrança é consultada de novo antes de qualquer baixa. "Limpar cobrança" usa a mesma consulta.

```
app/services/pagamentos/
    base.py              # BasePaymentGateway (ABC): gerar_cobranca(), consultar_status(), verificar_assinatura()
    asaas.py             # AsaasGateway(BasePaymentGateway): mais garantir_cliente(), cancelar_cobranca(), cobranca_existe() e registrar_webhook()
    crypto.py            # cifrar() e decifrar() da chave e do token do webhook
    exceptions.py        # GatewayIndisponivelError, AssinaturaInvalidaError, ...
    __init__.py          # factory: obter_gateway_da_credencial(credencial) -> AsaasGateway (conta do emissor)
```

**Desde o P2 (item 22.5, 06/12/2026):** o adaptador do Asaas e o cadastro existem, mas a emissão e o webhook em uso
seguem os da SumUp até o P3. `AsaasGateway` usa `https://api.asaas.com` (produção) ou
`https://api-sandbox.asaas.com` (teste) conforme o ambiente da credencial, manda a chave no cabeçalho `access_token`
e sempre um `User-Agent`. O cadastro fica em `app/services/pagamentos_cadastro.py` e nas telas
`/identity/pagamentos/empresas/` e `/identity/pagamentos/credenciais/` (só administrador, atrás de
`cobranca_whatsapp_habilitada()`). A credencial nasce inativa; ao ativar, o sistema gera um token novo, registra (ou
atualiza, se o endereço já estiver na conta) o webhook pela API e só então grava o token cifrado e liga a credencial
(D14). O endereço registrado é `/api/v1/webhooks/pagamentos/asaas/{webhook_id_publico}`; a rota que o atende nasce no
P3. Trocar a chave não mexe no token nem no id do webhook, e editar a empresa de pagamento não a religa. O adaptador
para antes de qualquer escrita quando a consulta que a antecede (clientes por CPF, webhooks da conta) não devolve a
lista esperada. `BasePaymentGateway` não muda até o P4 (a SumUp ainda a implementa).

Fontes do Asaas conferidas em 06/12/2026: `https://docs.asaas.com/docs/autenticação-1` (cabeçalho, `User-Agent`,
endereços e prefixos de chave por ambiente), `/reference/criar-novo-cliente`, `/reference/listar-clientes`,
`/reference/atualizar-cliente-existente`, `/reference/criar-nova-cobranca`, `/reference/recuperar-uma-unica-cobranca`,
`/reference/excluir-cobranca`, `/reference/criar-novo-webhook`, `/reference/listar-webhooks`,
`/reference/atualizar-webhook-existente`, `/docs/criar-novo-webhook-pela-api`, `/docs/webhook-para-cobrancas` e
`/reference/codigos-http-das-respostas`. As páginas de referência não mostram o corpo das respostas: o formato da
lista (`data`) e a lista completa de status da cobrança ficam para a homologação em sandbox do P4.

**Desde a parte 1 do P3 (item 22.6, 06/12/2026):** a rota `POST /api/v1/webhooks/pagamentos/asaas/{webhook_id_publico}`
existe (`app/routers/pagamentos_webhook.py`), pública e sem sessão. O serviço (`handle_webhook_asaas`) acha a
credencial pelo identificador do endereço, ativa ou não, e confere o cabeçalho `asaas-access-token` com o token dela;
endereço desconhecido, token errado e credencial com chave ou token ilegível respondem o mesmo 401 (o motivo fica só
no log). Evento sem `id` é recusado com 400 antes de gravar. O evento repetido que já foi tratado responde 200 sem
ser tratado de novo; o que ficou sem tratamento, porque a entrega anterior falhou no meio (resposta 500), é tratado
na nova entrega do Asaas, e a baixa repetida não tem efeito. Erro que se repete em toda entrega segue em 500 e pausa
a fila do Asaas depois de 15 falhas: os avisos ficam guardados lá até a correção. O lançamento é procurado pela cobrança
**e** pela credencial do endereço: o aviso de uma conta não mexe em lançamento emitido por outra. O status vem sempre
da reconsulta na conta do emissor (D12: `RECEIVED` dá baixa, `CONFIRMED` só no cartão); falha na reconsulta fica
registrada no evento e a resposta é 200 (D17); estorno e contestação só ficam registrados (D13). A baixa usa o
usuário do sistema e a origem `webhook`. A emissão em uso continua a da SumUp até a parte 2 do P3.

O que muda no cadastro, e substitui o que o parágrafo do P2 diz sobre o token e a troca de chave: o token do webhook
nasce uma vez, é gravado **antes** da chamada ao Asaas e é reusado nas ativações seguintes (uma falha no meio não
deixa o banco diferente do que ficou registrado na conta); a chave com prefixo de outro ambiente (`$aact_prod_` em
credencial de teste, `$aact_hmlg_` em credencial de produção) é recusada ao criar e ao trocar; trocar a chave esquece
o registro do webhook e desliga a credencial ativa até a próxima ativação, que registra o endereço na conta da chave
nova.

**Desde a parte 2 do P3 (item 22.6, 06/12/2026):** a emissão usa o Asaas e substitui o fluxo da SumUp descrito no §5.
`emitir_cobranca(transacao_id, emissor_tipo, usuario_id, conn)` (`app/services/pagamentos_cobranca.py`) segue esta
ordem:

1. Confere o lançamento (receita, pendente, com pagador e sem cobrança).
2. Escolhe o emissor entre as credenciais ativas do administrador vigente (D18): uma só é usada sem pergunta; com
   duas, quem emite escolhe pessoa física ou pessoa jurídica, e sem escolha a emissão é recusada; credencial cuja
   empresa de pagamento ou pessoa jurídica foi desativada não conta.
3. Exige CPF válido do pagador (D11) e ao menos um canal (D21): WhatsApp (configuração ativa, modelo aprovado da
   finalidade `envio_cobranca` e telefone válido) ou e-mail (configuração da Brevo e e-mail do pagador). Sem canal,
   para antes de chamar o Asaas.
4. Na conta do emissor: procura ou cria o cliente pelo CPF (sempre, porque o cliente pode ter sido removido no painel
   do Asaas) e cria a cobrança com a descrição genérica "Serviços — lançamento nº {id}" (D15) e vencimento igual ao
   do lançamento ou a hoje, o que for maior. O cliente leva o celular do pagador (item 22.17), porque o Asaas
   recusa o estorno de boleto de cliente sem celular; o cliente que já existia na conta recebe o celular só se não
   tiver um. E-mail e telefone fixo não vão, e as notificações do Asaas seguem desligadas.
5. Numa só transação, depois de conferir de novo o lançamento, o cadastro do pagador, os canais e a credencial: grava
   a cobrança, o link, o token, a credencial e o tipo do emissor (sempre o do titular da credencial), põe a mensagem
   do WhatsApp na fila (o modelo da Meta não muda, D24) e registra em `cobranca_envios` o resultado de cada canal. Se
   algo mudou ou a gravação falha, a cobrança recém-criada é cancelada no Asaas. Vale também para o banco ocupado
   por outro pedido, quando a transação nem chega a abrir: a abertura fica dentro do bloco que cancela.
6. Depois do `COMMIT`, manda o e-mail pela Brevo (D22), com o nome do emissor como remetente e o endereço da
   configuração (D23); o corpo vem de `app/templates/partials/email/cobranca.html` (pagador, emissor, valor,
   vencimento e o link `/pagamentos/r/{token}`, sem dado clínico). Falha no e-mail não desfaz a cobrança: fica em
   `cobranca_envios` como `falhou`. Cada linha de `cobranca_envios` também vai para a trilha de auditoria. Se o
   resultado do e-mail não puder ser gravado (banco ocupado), a emissão não vira erro: a cobrança e a linha do
   WhatsApp seguem valendo e o resultado do e-mail vai para o log, sem o endereço do pagador.

A tela do lançamento (`POST /financeiro/transacoes/{id}/cobranca-whatsapp`, caminho mantido pela D25) mostra o
emissor, os canais disponíveis e, depois da emissão, o resultado por canal. "Limpar cobrança" consulta e cancela a
cobrança na conta da credencial que a emitiu, ativa ou não: paga, dá a baixa; pendente ou vencida, cancela no Asaas e
libera o lançamento (inclusive para o outro emissor); com pagamento em confirmação, recusa; removida ou desconhecida
na conta, só libera. A cobrança limpa segue guardada em `cobrancas_anteriores`, porque pode ser restaurada no Asaas.
Ela guarda a última resposta do Asaas na limpeza (item 22.19): `DELETED` quando a limpeza cancelou a cobrança,
`NOT_FOUND` quando o cancelamento não a achou, o status consultado quando não houve cancelamento e, sem consulta
(cobrança sem credencial), o status que o lançamento tinha (item 22.18); os avisos seguintes do Asaas o atualizam.

Banco ocupado depois da chamada ao Asaas (item 22.13): em "Limpar cobrança" e na ativação da credencial, se o banco
está ocupado por outro pedido e a transação nem chega a abrir, nada é gravado, o que o Asaas já fez vai para o log
(cobrança cancelada, endereço de aviso registrado) e a tela diz isso e pede para repetir a ação. A repetição conserta:
a cobrança cancelada volta como removida e o lançamento é liberado; o mesmo endereço é atualizado, com o mesmo token.
Em "Limpar cobrança", o aviso sai do que o Asaas respondeu (item 22.16): cobrança cancelada, cobrança que o Asaas
já não encontrou ao cancelar ou cobrança já paga, caso em que a repetição dá a baixa.

Resposta da criação perdida (item 25.3): a cobrança vai ao Asaas com uma referência única por tentativa
(`externalReference` = número do lançamento, hífen e 8 caracteres). Se o tempo se esgota, se o Asaas responde 5xx ou se
a resposta vem incompleta, o sistema procura a cobrança por essa referência e a cancela antes de mostrar o erro; se não
a acha, o log traz a referência para conferir no painel do Asaas.

Lançamento com cobrança em aberto (item 25.3 do painel "Backlog QiON", decisão de Augusto de 16/12/2026): enquanto o
lançamento pendente tem cobrança, o serviço recusa mudar o valor, o vencimento ou o pagador, dar baixa à mão e cancelar,
e manda usar antes "Limpar cobrança", porque o link enviado continua pagável. Descrição, categoria e forma de pagamento
ainda mudam. No cancelamento com as parcelas futuras, uma parcela com cobrança em aberto recusa o pedido inteiro. O aviso
do Asaas e "Limpar cobrança" dão a baixa como antes. Exceção: a cobrança que o Asaas já recebeu
(`RECEIVED` ou `RECEIVED_IN_CASH`) ou estornou por inteiro (`REFUNDED`) não pode ser paga de novo, então o recebimento
estornado no sistema pode ser editado, baixado ou cancelado; é a única leitura de `gateway_status_bruto` por regra de
negócio. As outras situações (removida, estornada em parte, contestada, desconhecida na conta) também pedem "Limpar
cobrança", que só libera o lançamento. No cartão confirmado e ainda não recebido, estorne antes no Asaas. A recusa vale
também com a cobrança desligada no servidor: para limpar, ligue-a de novo.

A troca de chave de uma credencial com cobrança em aberto (decisão de Augusto, 06/12/2026) consulta essa cobrança
com a chave nova: se o Asaas a encontra, é a mesma conta e a troca segue; se responde 404, a chave é de outra conta e
a troca é recusada, com a orientação de criar uma credencial nova; qualquer outra resposta recusa com "não foi
possível conferir". Sem cobrança em aberto, a troca segue sem consulta. Aqui, "cobrança em aberto" é a cobrança
gravada num lançamento ainda pendente: o sistema só sabe que ela foi paga ou removida no Asaas quando o aviso chega ou
quando alguém usa "Limpar cobrança". Por isso a recusa orienta limpar a cobrança do lançamento ou criar uma credencial
nova.

**Desde o P4 (item 22.7, 07/12/2026):** a SumUp saiu do código: o adaptador (`app/services/pagamentos/sumup.py`), a
fábrica `obter_gateway(conn)`, o serviço `app/services/pagamentos_config.py` com a tela
`/identity/configuracoes/pagamentos`, a rota `POST /api/v1/webhooks/pagamentos/sumup` e a tabela
`usuario_pagamento_config` (migration 096). Os §4 a §6 abaixo descrevem aquela fase e ficam como histórico; vale o
que está acima. `BasePaymentGateway.gerar_cobranca` perdeu o parâmetro `return_url`, que só a SumUp usava. O webhook
do Asaas é o único, e os testes do tratamento do pagamento que só existiam no webhook antigo (cobrança já limpa,
evento novo do mesmo pagamento, forma de pagamento fora da lista) passaram para
`tests/routers/test_pagamentos_webhook_asaas.py`.

A cobrança nasce desligada e é ligada por servidor (decisão de Augusto, 07/12/2026): `QUION_COBRANCA_HABILITADA=true`
no `.env`, lida em `app/settings.py` e consultada por `cobranca_whatsapp_habilitada()` (`app/recursos.py`). Sem a
variável, as telas de empresas e credenciais e as rotas de cobrança respondem 404 e o cartão "Cobrança por link de
pagamento" das configurações não aparece. Liga-se primeiro no servidor de homologação, pelo roteiro
`docs/runbook_homologacao_pagamentos_asaas_sandbox.md`, e depois em cada cliente que tiver a conta no Asaas.

Reaproveita, sem modificar:
- `app/whatsapp/dispatcher.py` (crítico — só consumido via `repositories/mensageria.enfileirar()`)
- `app/services/financeiro.py::dar_baixa()`, `estornar()`, `_gerar_comissoes()` (estendidos, não duplicados — ver §5)
- `app/services/auditoria.py::registrar()` (já aceita `usuario_id=None`, `origem='webhook'`)
- `httpx` já configurado no projeto (mesmo padrão de timeout/retry de `app/whatsapp/api_client.py`)

---

## 4. Modelo de dados (corrigido, atualizado para SumUp)

Próxima migration confirmada (decisão D4, §0): **`062`** — reconfirmar `ls app/migrations/ | tail -1` no instante da execução mesmo assim (E2). Cada migration segue o padrão de recriação de tabela quando altera `CHECK`/constraint (modelo: migration 027 e 058), nunca `ALTER COLUMN`.

**Migration 062 — colunas de cobrança em `transacoes_financeiras`:**
```sql
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_nome TEXT;
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_cobranca_id TEXT;       -- SumUp: checkout.id
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_link_pagamento TEXT;    -- SumUp: checkout.hosted_checkout_url
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_status_bruto TEXT;      -- status textual cru do gateway (PENDING/PAID/FAILED/EXPIRED), para auditoria/depuração; única regra de negócio que o lê: §3, item 25.3

CREATE UNIQUE INDEX IF NOT EXISTS uq_transacoes_gateway_cobranca
    ON transacoes_financeiras(gateway_nome, gateway_cobranca_id)
    WHERE gateway_cobranca_id IS NOT NULL;
```
Correção de L4/E4 do doc original: **não existe uma coluna `gateway_status` que dita o status de negócio.** O status de negócio continua sendo só `transacoes_financeiras.status` (`pendente`/`pago`/`cancelado`, já existente), avançado exclusivamente por `dar_baixa()`/`cancelar()`/`estornar()`. `gateway_status_bruto` é só o valor cru do gateway (`PENDING`/`PAID`/`FAILED`/`EXPIRED` — os 4 únicos status de checkout confirmados na API da SumUp), guardado para depuração/conciliação manual — nunca muda o status de negócio; a única regra que o lê é a da cobrança em aberto (§3, item 25.3). Isso evita a divergência de duas fontes de verdade apontada em L4.

**Migration 063 — credenciais do gateway por usuário (mesmo padrão de `usuario_whatsapp_config`):**
```sql
CREATE TABLE IF NOT EXISTS usuario_pagamento_config (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id            INTEGER NOT NULL,
    gateway_nome          TEXT    NOT NULL CHECK (gateway_nome IN ('sumup')),  -- amplia em fase 2
    api_key_cifrada       TEXT    NOT NULL,     -- Bearer sup_sk_... (API key da conta SumUp da clínica)
    webhook_segredo_cifrado TEXT,               -- segredo compartilhado usado no HMAC de x-payload-signature
    ambiente              TEXT    NOT NULL DEFAULT 'producao' CHECK (ambiente IN ('sandbox','producao')),
    ativo                 INTEGER NOT NULL DEFAULT 1,
    criado_em             TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
    UNIQUE (usuario_id, gateway_nome)
);
```

**Migration 064 — log de webhooks recebidos (observabilidade, não mais deduplicação — ver §0.1):**
```sql
CREATE TABLE IF NOT EXISTS pagamento_webhook_eventos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    gateway_nome    TEXT    NOT NULL,
    checkout_id     TEXT    NOT NULL,   -- SumUp não expõe um evento_id — só o id do checkout, repetido a cada notificação
    payload_cifrado TEXT    NOT NULL,   -- mesmo padrão de app/whatsapp/lgpd.cifrar()
    processado_em   TEXT,
    erro            TEXT,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pagamento_webhook_eventos_checkout ON pagamento_webhook_eventos(gateway_nome, checkout_id);
```
Correção de escopo em relação à versão anterior deste documento: como o webhook da SumUp não carrega um `evento_id` de verdade (só repete o `id` do checkout a cada notificação — ver §0.1), esta tabela deixa de ter `UNIQUE (gateway_nome, evento_id)` como trava de correção. A idempotência de verdade já vem de graça de `dar_baixa()` (guarda `FIN-01`, rejeita transação não-`pendente`) — esta tabela vira só log de auditoria/depuração de quantas notificações chegaram, não uma constraint de integridade.

**Migration 065 — 10ª finalidade de mensageria (fecha L14):** recriar `wapp_templates` no padrão da migration 058, ampliando o `CHECK` de `finalidade` com `'envio_cobranca'`; mesma alteração espelhada em `mensagem_fila.finalidade` (mesmo CHECK, ver comentário da própria migration 058 sobre essa coluna espelhada); atualizar `app/whatsapp/finalidades.py` (`FINALIDADE_LABELS`, `CONTRATO_VARIAVEIS_DESCRICAO`) na mesma execução. Componente de template ganha um botão CTA URL dinâmico (decisão D1, §0) além das variáveis de texto do BODY — `CONTRATO_VARIAVEIS_DESCRICAO["envio_cobranca"]` deve refletir isso (ex.: `["Nome do paciente", "Valor da cobrança", "Data de vencimento"]` no BODY + a URL do botão como variável separada, fora da contagem de `{{n}}` do BODY).

**Migration 066 — usuário técnico do sistema (decisão D3, §0):**
```sql
-- SYSTEM_USER_ID: usuário técnico usado como ator de auditoria em ações automatizadas
-- (dar_baixa()/estornar() disparadas por webhook). Sem login possível — sem senha
-- utilizável, sem telefone, fora de qualquer fluxo de autenticação. Confirmar contra
-- o schema real de `usuarios` (papel/flags de bloqueio de login) no momento da execução.
INSERT INTO usuarios (nome, email, papel, ativo, ...) VALUES ('Sistema QiON', 'sistema@qion.local', 'sistema', 0, ...);
```
O `id` gerado por este INSERT vira `SYSTEM_USER_ID` — precisa ser lido de volta (não hardcoded como número mágico) e exposto a `dar_baixa()`/`estornar_manual_com_reembolso()` via uma função utilitária (`repositories/usuarios.py::obter_usuario_sistema(conn)`), não uma constante Python fixa, porque o `id` do SQLite depende da ordem real de execução das migrations em cada ambiente.

---

## 5. Fluxo de emissão da cobrança

> **Substituído em 06/12/2026 (item 22.6).** Os passos abaixo são os da SumUp e ficam como histórico até a remoção
> no P4. O fluxo em vigor, pelo Asaas, está no §3, "Desde a parte 2 do P3".

1. Usuário autenticado clica "Enviar Cobrança via WhatsApp" numa transação `pendente` existente (não cria uma transação nova — reaproveita o fluxo de lançamento manual já existente em `financeiro.py`).
2. `services/pagamentos/__init__.py::obter_gateway(conn)` lê a configuração ativa do administrador vigente em `usuario_pagamento_config`, decifra a API key, instancia `SumUpGateway`.
3. `SumUpGateway.gerar_cobranca(transacao)` chama `POST /v0.1/checkouts` via `httpx.AsyncClient` (mesmo padrão de timeout/tratamento de erro de `app/whatsapp/api_client.py`), enviando `checkout_reference=str(transacao.id)` (correlação nativa da própria SumUp — evita uma segunda tabela de mapeamento) e `return_url` apontando para o endpoint de webhook do QiON; grava `gateway_nome`/`gateway_cobranca_id` (= `checkout.id`)/`gateway_link_pagamento` (= `checkout.hosted_checkout_url`) na transação existente (não um `UPDATE` solto — dentro do `service`, com `auditoria.registrar(..., origem='ui')`, igual ao padrão de `atualizar_transacao`).
4. Service monta `template_params` para a finalidade `envio_cobranca` (nome do paciente, valor formatado, vencimento no BODY; `hosted_checkout_url` como variável do botão CTA URL — decisão D1, §0) e chama `repositories/mensageria.enfileirar(dados, usuario_id, conn)` — **não** chama `dispatcher.py` diretamente (L13).
5. Dispatcher existente processa a fila normalmente; nada muda no worker.

## 6. Fluxo de confirmação (webhook)

1. `POST /api/v1/webhooks/pagamentos/{gateway}` — endpoint público, sem sessão, um handler por gateway — **novo router** `app/routers/pagamentos_webhook.py` (não reaproveita o router do WhatsApp; domínio diferente).
2. `SumUpGateway.verificar_assinatura(request)` — HMAC-SHA256 contra `webhook_segredo_cifrado`, comparado ao header `x-payload-signature` (confirmar a construção exata do hash — corpo bruto vs. algo mais — contra exemplo oficial no momento da implementação, não presumir); mesmo *princípio* de falha fechada fora de `QUION_TESTING=true` que `verificar_assinatura()` do WhatsApp já usa, mas **não** a mesma implementação (E4).
3. O payload da SumUp é magro — só `{"event_type": "CHECKOUT_STATUS_CHANGED", "id": "<checkout_id>"}`, sem o status novo (§0.1). Grava uma linha em `pagamento_webhook_eventos` (log, não trava de dedup — ver §4) e localiza a `transacao_financeira` por `gateway_cobranca_id = id` recebido (usa o índice único de `transacoes_financeiras`).
4. `SumUpGateway.consultar_status(checkout_id)` — chamada de saída autenticada (`GET /v0.1/checkouts/{id}`, API key da própria clínica) para obter o status **real e atual** — o webhook nunca é tratado como fonte de verdade.
5. Mapeia o status retornado para uma ação de negócio:
   - `PAID` → `financeiro.dar_baixa(transacao_id, data_pagamento, forma_pagamento, conn, usuario_id=SYSTEM_USER_ID, origem='webhook')` *(assinatura estendida — ver §7; decisão D3)*
   - `FAILED` → nenhuma ação de status (mantém `pendente`; só atualiza `gateway_status_bruto` para exibição — cliente pode tentar pagar de novo no mesmo link)
   - `EXPIRED` → nenhuma baixa automática nesta fase; decisão de auto-cancelar (`cancelar()`) fica para Fase 3, não Fase 1 — mudar o status de uma transação sem confirmação humana é uma decisão de produto, não só técnica
   - transação já não-`pendente` (fora de ordem, L2, ou segunda notificação do mesmo checkout) → idempotente por construção: `dar_baixa()` já rejeita transação que não está `pendente`; handler captura e responde `200 OK` (evento aceito e descartado, não é erro). Exceção (item 1.32 do painel "Backlog Aprendizado Coevolutivo"): `PAID` num lançamento cancelado, ou num lançamento pago por uma cobrança anterior, grava em `pagamento_webhook_eventos.erro` um aviso que começa por `CONFERIR:` e vai ao log, para conferência manual
   - **cobrança anterior (item 1.32):** "Limpar cobrança" guarda o checkout limpo em `cobrancas_anteriores` (migration 086), porque o link continua válido no gateway, que não tem cancelamento. O webhook de um checkout que já não é o do lançamento procura nessa tabela: `PAID` com o lançamento ainda `pendente` dá a baixa (`resultado = 'baixa_aplicada'`); com o lançamento já baixado ou cancelado, grava o aviso `CONFERIR:` (`resultado = 'conferir'`). O `gateway_status_bruto` do lançamento só é gravado quando o checkout consultado é o que o lançamento ainda tem; o da cobrança anterior fica na própria linha de `cobrancas_anteriores`
   - **não existe, nesta API, um status de checkout equivalente a "estornado"/"chargeback"** (§0.1) — nenhuma ação automatizada de estorno é disparada a partir deste webhook nesta fase
6. Responde `200 OK` sempre que o processamento (mesmo que "sem ação") for concluído sem erro — a SumUp reenvia com backoff exponencial (até 9 tentativas) se não receber 200, então um `200` prematuro antes de persistir a baixa recriaria o mesmo problema de duplicidade que o design evita de outra forma; a resposta só sai depois do `COMMIT`.
7. Grava `log_auditoria` com `origem='webhook'` (valor real do CHECK — o doc de referência original citava um valor, `sistema_webhook`, que não existe no schema atual).

## 7. Extensão necessária nos services financeiros (decisão de ator sistêmico — fecha L4, decisão D3 em §0)

`dar_baixa()` e `estornar()` hoje assumem um usuário humano autenticado. Decidido por Augusto (D3): **Opção 1 refinada** — nem o parâmetro puro (`usuario_id: int | None = None`) nem o usuário técnico isolado, mas os dois combinados:

- Estender as assinaturas para `usuario_id: int, origem: str = "ui"` (mantendo `usuario_id` sempre preenchido, nunca `None` — evita zonas cinzentas em telas que já assumem um usuário real por trás de todo lançamento), propagando `origem` explicitamente para `auditoria.registrar()`.
- Em toda chamada automatizada (webhook), `usuario_id=SYSTEM_USER_ID` — o `id` do usuário técnico provisionado na Migration 066, obtido via `repositories/usuarios.py::obter_usuario_sistema(conn)`, nunca hardcoded.
- Revisão de todos os call sites existentes de `dar_baixa()`/`estornar()` é obrigatória (mudança de assinatura de duas funções já em produção) — cada um passa a enviar `origem='ui'` explicitamente (comportamento inalterado) além do `usuario_id` humano que já enviava.
- `estornar()` continua exigindo `papel == 'administrador'` para o caminho humano (UI) — nenhum caminho automatizado de estorno é criado nesta fase (§0.1: a API da SumUp não confirma um evento de estorno/chargeback disparável por webhook). Se um estorno humano precisar refletir na SumUp, a Fase 2 estende `estornar()` para também chamar o endpoint de reembolso da SumUp como efeito colateral — segue sendo uma ação de administrador, não sistêmica.

---

## 8. Segurança, idempotência e LGPD

- Falha fechada por padrão fora de `QUION_TESTING=true` (mesmo princípio de `webhook_handler.py`), mas implementação de assinatura própria da SumUp (HMAC-SHA256, header `x-payload-signature` — E4).
- Payload bruto do webhook cifrado antes de gravar (mesmo padrão `lgpd.cifrar()` já usado no webhook do WhatsApp).
- Credenciais de gateway nunca em `.env` — sempre em `usuario_pagamento_config`, cifradas (mesmo padrão Fernet de `usuario_whatsapp_config`).
- Idempotência por reconsulta, não por deduplicação de evento: como o webhook nunca é tratado como fonte de verdade (§6), um webhook repetido só gera uma segunda chamada de leitura (`consultar_status()`) — inofensiva — seguida de uma segunda tentativa de `dar_baixa()` que a guarda `FIN-01` já rejeita.
- `BEGIN IMMEDIATE` em toda gravação de webhook, com releitura do estado dentro da trava antes de agir — mesmo padrão `FIN-01`/`FIN-03` já usado em `dar_baixa()`/`estornar()`.
- Toda mutação automatizada grava em `log_auditoria` com `origem='webhook'` e `usuario_id=SYSTEM_USER_ID` (valor real do CHECK — corrige o valor inventado no doc de referência).
- Endpoint de verificação pública de status de pagamento (se existir) deve seguir o padrão já usado na verificação de documentos: `secrets.compare_digest`, resposta 404 idêntica para "não encontrado" e "não autorizado", evitando enumeração de IDs.

## 9. Testes (regra T7 — vinculante)

Antes de implementar `SumUpGateway`, `pagamentos_webhook.py` ou a extensão de `dar_baixa()`/`estornar()`: escrever os testes a partir desta especificação, confirmar falha por `AssertionError`, só então implementar. Casos mínimos:
- Webhook repetido para o mesmo `checkout_id` não gera segunda baixa nem segunda comissão (idempotência por reconsulta, não por `evento_id` — não existe `evento_id` de verdade nesta API).
- Webhook de transação já paga (fora de ordem, ou segunda notificação) responde `200 OK` sem erro e sem duplicar auditoria.
- Assinatura inválida/ausente (`x-payload-signature`) é rejeitada fora de `QUION_TESTING=true`.
- `consultar_status()` retornando `FAILED`/`EXPIRED` não altera `transacoes_financeiras.status` (mantém `pendente`), só atualiza `gateway_status_bruto`.
- `dar_baixa()` chamada com `usuario_id=SYSTEM_USER_ID, origem='webhook'` grava `log_auditoria.origem='webhook'` e ainda dispara `_gerar_comissoes()`.
- Mock do cliente SumUp via `httpx` (nenhum teste depende de rede real — `pytest-timeout` global de 30s já proíbe isso), cobrindo tanto a criação do checkout quanto a chamada de `consultar_status()` pós-webhook.
- `check_backend_conformance.py` (regras BR*) e `check_python_conformance.py` verdes sobre os novos repositórios/services.

## 10. Conformidade canônica aplicável

- SQL de busca textual (ex.: tela de conciliação por nome de gateway) usa `normalize(col) LIKE normalize(?)` — nunca `LIKE ?` puro.
- `app/whatsapp/dispatcher.py` não é tocado — só consumido via `repositories/mensageria.enfileirar()`.
- Nenhum lote inclui bump de versão, tag ou atualização de `CHANGELOG.md` — ação exclusiva do usuário via `docs/prompt_governanca_versao.md`.
- Fim de cada lote: `pytest` verde + `python scripts/check_conformance.py` saída 0 + commit convencional (`feat(pagamentos): ...`).
- Este documento (`docs/especificacao_integracao_pagamentos_whatsapp.md`) acompanha o commit do lote que o originou, nunca fica como arquivo não rastreado.

## 11. Riscos e mitigação

| Risco | Impacto | Mitigação |
|---|---|---|
| Aprovação do template Meta categoria UTILITY para cobrança demora/é rejeitada | Bloqueia Fase 1 inteira | Submeter o template à Meta na primeira semana da Fase 1, em paralelo ao desenvolvimento do backend — não depois (decisão D2 já tomada, falta só submeter) |
| Webhook magro exige uma chamada de saída extra (`consultar_status()`) para cada notificação | Latência extra na confirmação; falha se a API da SumUp estiver indisponível no momento da consulta | Retry com backoff no `consultar_status()`; se a consulta falhar, responder `5xx` (não `200`) para a SumUp reenviar depois — nunca marcar como processado sem ter lido o status real |
| Divergência entre `status` de negócio e `gateway_status_bruto` | Conciliação financeira incorreta | `gateway_status_bruto` nunca muda o `status` (§4) e só é lido pela regra da cobrança em aberto (§3, item 25.3); toda transição passa por `dar_baixa()` |
| Construção exata do HMAC de `x-payload-signature` não confirmada em detalhe (só que é HMAC-SHA256, contra um segredo) | Implementação de `verificar_assinatura()` pode sair incorreta se a construção for presumida | Confirmar contra um exemplo de código/SDK oficial da SumUp no início da Fase 1, antes de escrever a função — não presumir corpo bruto sem checar |
| Vazamento de API key de gateway | Fraude financeira em nome da clínica | Mesmo padrão Fernet de `usuario_whatsapp_config`, nunca em `.env` |
| Estorno/chargeback futuro sem gatilho automatizado confirmado | Se a SumUp expuser um evento de disputa mais tarde, o QiON não reage a ele automaticamente | Aceito nesta fase (§0.1) — estorno continua 100% humano via `estornar()`; revisitar só se um evento real de chargeback for confirmado na documentação |
| Ambiente local sem forma de testar webhook antes do deploy | Bugs só descobertos em produção | Decisão D5 já tomada: reaproveitar túnel existente (`app/whatsapp/tunnel.py`) **Superada em 25/09/2026 (item 19.22):** o túnel foi removido; o teste de webhook usa a instância publicada. |

---

## 12. Plano de ação faseado

Ver o artefato de acompanhamento publicado separadamente para o detalhamento em tarefas, responsáveis e status. Resumo das fases:

- **Fase 0 — Decisões de design — CONCLUÍDA em 02/09/2026 (ver §0):** botão CTA URL dinâmico (D1); categoria UTILITY (D2); ator sistêmico — Opção 1 refinada com `SYSTEM_USER_ID` (D3); próxima migration `062` (D4); reaproveitar túnel existente (D5; superada em 25/09/2026, item 19.22: o túnel foi removido); gateway piloto SumUp (D6).
- **Fase 1 — MVP SumUp:** migrations 062–066; `BasePaymentGateway` + `SumUpGateway` (com `consultar_status()` de primeira classe); extensão de `dar_baixa()`/`estornar()` para `usuario_id`+`origem` explícitos; provisionamento do usuário técnico (`SYSTEM_USER_ID`); router de emissão (UI) + router de webhook magro (busca status antes de agir); finalidade `envio_cobranca` + template com botão CTA URL aprovado; testes T7; conformidade verde.
- **Fase 2 — Multi-gateway:** `MercadoPagoGateway`/`EfiGateway` sobre a mesma interface; tela de configuração por clínica para escolher gateway ativo; `estornar()` estendido para também acionar o reembolso na SumUp quando aplicável.
- **Fase 3 — Hardening operacional:** tela de conciliação manual (usa `normalize()`), decisão sobre auto-cancelamento de checkouts `EXPIRED`, alertas de link "órfão" (L8), métricas de taxa de conversão do link, revisão de retenção/expurgo de `pagamento_webhook_eventos`.

---

*Documento gerado a partir de auditoria cruzada com o código-fonte real do repositório QiON (v1.52.1) e da documentação oficial da SumUp (`developer.sumup.com`), em 02/09/2026. Onde este documento e o código/API divergirem no futuro, o código/API é a fonte de verdade — atualizar aqui.*

Sources:
- [API Reference | SumUp Developer](https://developer.sumup.com/api)
- [Webhooks | SumUp for Developers](https://developer.sumup.com/docs/online-payments/introduction/webhooks/)
- [Getting Started (Webhooks) | SumUp Developer](https://developer.sumup.com/webhook-docs/introduction/getting-started)
- [Payment Methods | SumUp Developer](https://developer.sumup.com/online-payments/payment-methods)
- [Checkouts — Get | SumUp Developer](https://developer.sumup.com/api/checkouts/get)
