# Parecer Técnico — Reset manual de cobrança de gateway em checkouts SumUp expirados

**Data:** 2026-09-08 (decisão confirmada por Augusto no mesmo dia, após 1ª rodada de revisão)
**Autor:** Assistente técnico (Cowork, a pedido de Augusto)
**Escopo:** responder à decisão em aberto na Fase 3 (Hardening operacional) de `docs/especificacao_integracao_pagamentos_whatsapp.md` §12 (linha 254): *"decisão sobre auto-cancelamento de checkouts `EXPIRED`"*. A decisão confirmada (§6) muda o enquadramento original da pergunta — deixa de ser uma política *automática* de cancelamento e passa a ser uma ação *manual* de reset dos campos de gateway, desacoplada da expiração do link. Não cobre os demais itens da mesma Fase 3 (tela de conciliação manual, alertas de link "órfão" — L8, métricas de conversão, retenção/expurgo de `pagamento_webhook_eventos`) — cada um é um item separado do backlog "Backlog QiON — Sequenciamento" e fica fora do escopo deste documento.

---

## 1. Por que esta decisão ficou em aberto

A Fase 1 (MVP SumUp, executada e verificada em 08/09/2026 — ver `qion-integracao-pagamentos-whatsapp.md`) implementou o fluxo de emissão e confirmação de cobrança, mas deixou o tratamento do status `EXPIRED` deliberadamente inerte. O próprio texto da especificação (`docs/especificacao_integracao_pagamentos_whatsapp.md:192`) já registrava o motivo:

> `EXPIRED` → nenhuma baixa automática nesta fase; decisão de auto-cancelar (`cancelar()`) fica para Fase 3, não Fase 1 — mudar o status de uma transação sem confirmação humana é uma decisão de produto, não só técnica.

Este parecer investiga o código real (confirmando que a lacuna continua exatamente como descrita) e levanta um efeito colateral concreto — não discutido na especificação original — que muda o cálculo de custo/benefício da decisão.

## 2. Estado atual do código (confirmado por inspeção direta em 08/09/2026)

- **Nenhum documento correspondente existe** — `ls docs/ docs/archive/` não retorna nenhum `parecer_tecnico_cancelamento*`/`*checkout*expirad*`. O item é genuinamente novo, não uma duplicata.
- **O webhook já distingue `EXPIRED`, mas não age sobre ele:** `app/services/pagamentos_webhook.py:80-83` — comentário explícito "`FAILED / EXPIRED / PENDING / desconhecido: nenhuma ação de status de negócio, só registra o status cru do gateway`", seguido de `repo_pag.atualizar_gateway_status_bruto(transacao["id"], status["gateway_status_bruto"], conn)`. O status de negócio (`transacoes_financeiras.status`) permanece `'pendente'` indefinidamente.
- **`transacoes_financeiras.status` só aceita três valores** — `CHECK (status IN ('pendente', 'pago', 'cancelado'))` (`app/migrations/054_financeiro.sql:98`). Não existe um quarto estado "expirado" nem "morto" — só `cancelado` representa isso hoje.
- **O mecanismo de cancelamento já existe e está pronto para reaproveitamento:** `financeiro.cancelar(transacao_id, conn, usuario_id, cancelar_futuras=False)` (`app/services/financeiro.py:517-559`) já recusa transação `'pago'` ou já `'cancelado'` (linhas 521-524), relê dentro de `BEGIN IMMEDIATE` (linha 525, guarda FIN-03 contra corrida com uma baixa concorrente), grava `log_auditoria` tipo `SOFT_DELETE` (linha 537) e suporta `cancelar_futuras` para grupos de parcela (não aplicável a uma cobrança avulsa via link). Nenhuma função nova de cancelamento precisaria ser escrita.
- **A identidade de ator sistêmico já existe:** `repositories/identity.py::obter_usuario_sistema(conn)` (linhas 401-430) — get-or-create idempotente do usuário técnico, já em uso por `dar_baixa()` no caminho `PAID` do mesmo webhook. `log_auditoria.origem` aceita `'sistema'` além de `'webhook'`/`'ui'`/`'importacao'` (`CHECK` em `app/migrations/053_log_auditoria.sql:12`) — cobre tanto um gatilho dentro do próprio webhook quanto um processo de fundo (scheduler), sem precisar de migration nova.
- **Precedente de processo de fundo já existe e é barato de replicar:** `app/main.py:90-106` (`lifespan`) já registra 4 `asyncio.create_task(...)` para loops recorrentes (`iniciar_dispatcher`, `iniciar_loop_sincronizacao`, `iniciar_scheduler`, `iniciar_purge_loop`) — adicionar um quinto loop de varredura de pagamentos seguiria o mesmo padrão, sem infraestrutura nova.

## 3. Achado externo — o que a SumUp garante (e o que não garante) sobre expiração

Pesquisa realizada nesta sessão na documentação oficial (`developer.sumup.com`), citada literalmente:

- **Janela de expiração confirmada:** *"A Hosted Checkout session is available for 30 minutes. After that, unpaid sessions show an expired or not found page."* ([Hosted Checkout | SumUp Developer](https://developer.sumup.com/online-payments/checkouts/hosted-checkout)) — a página do link mostra "expirado" ao paciente automaticamente após 30 minutos sem pagamento, sem exigir nenhuma ação do QiON.
- **Cobertura do webhook não é garantida para expiração passiva:** a documentação de webhooks ([Webhooks | SumUp Developer](https://developer.sumup.com/online-payments/webhooks)) confirma que o único evento existente é `CHECKOUT_STATUS_CHANGED`, mas **não afirma explicitamente** que a expiração passiva (o cliente simplesmente não paga e o tempo se esgota, sem reabrir o link) dispara esse evento — só documenta o evento para o caso geral de "mudança de status". Não há garantia documentada de que o QiON será notificado quando um checkout expira sem interação nenhuma do pagador.

**Consequência técnica:** um mecanismo que dependa *só* do webhook para reagir a `EXPIRED` corre o risco real de nunca disparar para o caso mais comum (paciente simplesmente ignora a cobrança) — o próprio código já teria, então, uma "decisão" que nunca é executada na prática. Isso favorece complementar qualquer gatilho reativo com uma varredura periódica que reconsulte `consultar_status()` ativamente (mesmo princípio já adotado em todo o design: "o webhook nunca é tratado como fonte de verdade", §6 da especificação) — não decidir com base na idade local do registro.

## 4. Achado central — cancelar a transação tem um efeito colateral que a especificação original não discutiu

`financeiro.cancelar()` não "limpa o link" — ele **encerra o lançamento financeiro inteiro** (`status = 'cancelado'`, estado final, sem caminho de volta a `'pendente'` no schema atual). Isso colide com o fluxo de reemissão já existente:

`app/services/pagamentos_cobranca.py::emitir_cobranca_whatsapp()` (linhas 18-38) exige explicitamente `transacao["status"] == "pendente"` para gerar um novo checkout (linhas 27-28: `if transacao["status"] != "pendente": raise ValueError("Apenas lançamentos pendentes podem receber cobrança.")`). E, quando a condição é satisfeita, a própria função **sobrescreve** os campos de gateway do lançamento existente com os dados do novo checkout (linhas 76-87, `repo_pag.atualizar_gateway_transacao(...)`) — ou seja, **hoje, sem nenhuma mudança de código, um administrador já pode clicar "Enviar Cobrança via WhatsApp" de novo no mesmo lançamento depois que o link expirar**, porque `status` nunca sai de `'pendente'` no caminho `EXPIRED` atual (§2 acima). Um novo link é gerado sobre o mesmo lançamento, sem duplicar o registro financeiro.

Se a Fase 3 implementar `cancelar()` automaticamente ao detectar `EXPIRED`, essa reemissão simples deixa de ser possível: o lançamento passa a `'cancelado'` (estado final) e a única forma de cobrar o mesmo valor de novo passa a ser criar um **lançamento novo** — com o risco de duplicar registros no financeiro ("Consulta — Nome" e depois "Consulta — Nome (2)") toda vez que um paciente demorar mais de 30 minutos para pagar, o que, para uma cobrança por link de WhatsApp, é um cenário comum, não uma exceção.

Ou seja: a pergunta "devemos cancelar automaticamente?" tem uma resposta técnica objetiva ("é possível, o mecanismo já existe") e uma resposta de produto que muda dependendo do que se quer priorizar — **encerramento contábil automático de cobranças mortas** vs. **facilidade de reenviar a mesma cobrança sem fricção**. A especificação original (§6, §12) não discutiu esse trade-off porque foi escrita antes de a Fase 1 existir em código — não havia ainda `emitir_cobranca_whatsapp()` para constatar essa dependência de `status == 'pendente'`.

## 5. Opções que foram avaliadas

### 5.1 Gatilho (como detectar e agir sobre a expiração) — ficou sem objeto

Esta seção documenta a análise original, preservada para rastreabilidade — **a decisão de Augusto em §6 torna esta escolha sem objeto** (ver 6.1).

| Opção | Descrição |
|---|---|
| A — Reativo | Agir dentro do próprio `handle_webhook_sumup()` quando `status["status"] == "EXPIRED"` |
| B — Proativo | Novo loop periódico que reconsulta `consultar_status()` de transações `pendente` antigas |
| C — Combinado (A + B) | A + B como rede de segurança |

### 5.2 O que "cancelar" deve significar (decisão de produto — ver Achado §4)

| Opção | Descrição | Efeito sobre reemissão |
|---|---|---|
| (a) Cancelamento pleno | Chamar `financeiro.cancelar()` como está — `status → 'cancelado'` | Reemitir a mesma cobrança passa a exigir um lançamento novo |
| **(b) Reset do link, sem cancelar — ESCOLHIDA** | Não usar `cancelar()`; limpar só os campos de gateway (`gateway_nome`/`gateway_cobranca_id`/`gateway_link_pagamento`/`gateway_link_token`/`gateway_status_bruto`) da própria transação, mantendo `status = 'pendente'` | Nenhuma mudança de comportamento — reemissão continua tão simples quanto hoje |
| (c) Cancelamento após prazo de graça mais longo | Só cancelar se a transação seguir `pendente` por um prazo bem maior que os 30 min do checkout | Preserva a janela de reenvio imediato; só encerra lançamentos genuinamente abandonados |

Este parecer recomendava originalmente a opção (c). Augusto optou pela (b) por um motivo de produto mais amplo do que a hardening do checkout expirado isoladamente — ver §6.

## 6. Decisões confirmadas (por Augusto, 08/09/2026 — substituem as recomendações de §5)

### 6.1 A expiração do link não deve, por si só, mudar o status da transação (fecha D1 e a metade "automática" de D2)

Confirmado por Augusto: *"a janela de expiração do link de cobrança nada tem a ver com o status da transação."* Isso não é apenas a escolha da opção (b) sobre (a)/(c) — é mais forte: **nenhum gatilho automático liga a expiração (ou qualquer outro evento passivo do gateway) a uma mudança de estado da transação.** D1 (qual gatilho automático usar) fica sem objeto — não há mais gatilho automático nenhum a desenhar; nenhum scheduler, nenhuma varredura periódica, nenhuma ampliação do webhook para reagir a `EXPIRED`. O webhook continua exatamente como está hoje (`app/services/pagamentos_webhook.py:80-83`) para o caminho `EXPIRED`/`FAILED`/`PENDING`.

### 6.2 A liquidação do pagamento continua sendo o único evento automático que muda `status` (confirma comportamento já implementado)

Confirmado por Augusto: *"a liquidação do pagamento, sim, deve atualizar o status da transação para `'pago'`."* Isso já é exatamente o que `handle_webhook_sumup()` faz hoje no caminho `PAID` (`dar_baixa(..., usuario_id=obter_usuario_sistema(conn), origem="webhook")`) — nenhuma mudança de código necessária aqui. Citado no parecer só para deixar registrado que essa decisão foi revisada e confirmada como correta, não para reabrir.

### 6.3 Contexto que motivou a escolha — múltiplos gateways por transação, um ativo por vez (Fase 2 futura)

Augusto: *"vamos implementar integrações com outros meios de pagamento na Fase 2 (Mercado Pago/Efí, tela de escolha de gateway)"* e *"uma mesma transação pode ser cobrada por meios de pagamento diferentes, com um meio de pagamento utilizado por vez, com o devido cancelamento da que eventualmente estiver ativa. O cancelamento da cobrança (limpar os campos de gateway), inclusive, também deve ser feito de forma ativa pelo usuário (o cliente pode pedir para mudar a empresa do meio de pagamento, por exemplo)."* Isso já estava na especificação original como Fase 2 (§12: "Fase 2 — Multi-gateway") — não é uma antecipação de trabalho, é o motivo de produto para preferir (b): a mesma ação de "limpar cobrança" que resolve o caso do link expirado hoje é exatamente a ação que o usuário vai precisar quando quiser trocar de gateway na Fase 2, então vale desenhá-la de forma genérica (por gateway, não específica de `EXPIRED`) desde já.

### 6.4 Mecanismo escolhido: opção (b) — reset dos campos de gateway, ação manual do usuário

`gateway_nome`, `gateway_cobranca_id`, `gateway_link_pagamento`, `gateway_link_token` e `gateway_status_bruto` voltam a `NULL` na transação; `status` permanece `'pendente'`; `financeiro.cancelar()` nunca é chamado por este fluxo. Disparado só por ação explícita de um usuário autenticado (mesmo grupo de papel de "Enviar Cobrança via WhatsApp" — `administrador`/`colaborador`), nunca automaticamente.

### 6.5 Guarda de segurança contra corrida com pagamento tardio (decisão adicional desta revisão, confirmada por Augusto)

Como o reset pode acontecer a qualquer momento — inclusive com o checkout SumUp ainda "vivo" dentro da janela de 30 minutos (o próprio cenário de troca de gateway do §6.3 não pressupõe que o link antigo já expirou) — existe uma corrida real: se os campos forem limpos exatamente quando o pagador está terminando de pagar no link antigo, um webhook que chegue depois não encontra mais nenhuma transação correspondente (`buscar_transacao_por_gateway_cobranca_id` retorna vazio — `app/services/pagamentos_webhook.py:48-53` já trata isso como não-erro, silenciosamente) e o pagamento recebido pela clínica na SumUp nunca seria refletido como `'pago'` no QiON.

**Confirmado:** antes de limpar os campos, a ação reconsulta o status real do checkout (`gateway.consultar_status(gateway_cobranca_id)`) — mesmo princípio já usado em todo o design ("o webhook nunca é tratado como fonte de verdade", §6 da especificação original). Se a reconsulta retornar `PAID`, a ação **não reseta**: aplica `dar_baixa()` normalmente (mesmo caminho do webhook) e informa ao usuário que a cobrança já havia sido paga, em vez de limpar os campos.

### 6.6 Escopo de implementação (pronto para o prompt de execução)

- Nova função de serviço em `app/services/pagamentos_cobranca.py` (mesmo arquivo de `emitir_cobranca_whatsapp()`), gateway-agnostic (usa `obter_gateway(conn)`/`BasePaymentGateway`, não hardcoda SumUp) — preparada para a Fase 2 sem precisar ser revisitada quando outros gateways existirem.
- Novo botão na UI de transação (`app/templates/financeiro/transacoes/detalhe.html`), visível quando `transacao.gateway_cobranca_id` está preenchido e `status == 'pendente'` — hoje o template não mostra nenhuma informação do gateway ao usuário (achado desta revisão), então o botão vem acompanhado de uma exibição mínima do `gateway_status_bruto` atual.
- Nenhuma migration — só limpeza de colunas já existentes (Migration 062).
- Detalhamento completo (arquivos, lotes, testes, critérios de aceite) em `docs/archive/prompt_reset_cobranca_gateway_pagamentos.md`, gerado na sequência deste parecer.

## 7. Próximo passo

Decisão fechada. Prompt de execução gerado em `docs/archive/prompt_reset_cobranca_gateway_pagamentos.md` (mesmo dia) — executado em 2026-09-09 (commits `a73f4fc`, `0082221` e `efde9dd`).

---

Sources:
- [Hosted Checkout | SumUp Developer](https://developer.sumup.com/online-payments/checkouts/hosted-checkout)
- [Webhooks | SumUp Developer](https://developer.sumup.com/online-payments/webhooks)
