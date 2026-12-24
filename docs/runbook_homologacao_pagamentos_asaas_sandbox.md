# Runbook — Homologação da cobrança pelo Asaas no ambiente de teste (sandbox)

> Procedimento reexecutável (função `runbook_` de `docs/protocolo_editorial_documentacao.md`). Nasceu no item 22.7
> do backlog (P4 da troca SumUp → Asaas). Executa quem opera o servidor de homologação. Usa só a conta de teste do
> Asaas: nenhuma cobrança real e nenhum paciente real. Especificação:
> `docs/especificacao_integracao_pagamentos_whatsapp.md`.

## 0. Para que serve

Os prompts do Asaas foram testados só com respostas simuladas. Este roteiro prova, contra o Asaas e a Brevo de
verdade, o que os testes não alcançam: as telas no navegador, o aviso de pagamento chegando ao servidor e as
premissas da tabela da seção 8. É a prova que antecede a primeira cobrança de um cliente.

Em qualquer divergência: anote o passo, o que era esperado e o que aconteceu (com a hora), e **não corrija nada no
servidor**. Divergência vira item do backlog.

## 1. Antes de começar

1. **Servidor de homologação publicado** (precisa de endereço público: o aviso do Asaas não chega a uma máquina
   local), na versão que traz a migration 096 e a variável `QUION_COBRANCA_HABILITADA`. Confira a versão na página
   `/sobre` e que `QUION_PUBLIC_BASE_URL` do `.env` é o endereço público, com `https://` e sem barra no fim.
2. **Asaas, ambiente de teste** (`https://sandbox.asaas.com`): duas contas de teste, A e B, cada uma com a sua chave
   de API (as chaves de teste começam por `$aact_hmlg_`). A conta B serve à prova da troca de chave (seção 7) e ao
   emissor pessoa jurídica.
3. **Brevo:** e-mail configurado no sistema (Configurações → Recuperação de senha por e-mail), com remetente
   verificado.
4. **WhatsApp:** configuração ativa e um modelo aprovado ligado à finalidade `envio_cobranca`.
5. **Dados de teste:** uma pessoa fictícia com CPF válido, telefone e e-mail que você controla; uma pessoa jurídica
   ativa do administrador; lançamentos de receita pendentes em nome da pessoa fictícia.

## 2. Ligar a cobrança no servidor

No servidor, como root:

    grep -n QUION_COBRANCA_HABILITADA /opt/qion/.env
    echo 'QUION_COBRANCA_HABILITADA=true' >> /opt/qion/.env
    sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
      && systemctl restart qion

Rode o `echo` só se o `grep` não achar a linha; se achar com outro valor, edite a linha. Conferência: em
Configurações aparece o cartão "Cobrança por link de pagamento", com o botão "Empresas e credenciais do Asaas".
Para desligar: apague a linha (ou troque o valor por `false`) e reinicie o serviço com o mesmo comando acima,
que confere antes o segredo de sessão; o cartão some e as rotas de cobrança voltam a responder 404.

## 3. Cadastro de empresa e credencial

| # | Passo | Esperado |
|---|---|---|
| 3.1 | Cadastre a empresa de pagamento "Asaas" | A empresa aparece na lista, ativa |
| 3.2 | Crie a credencial de pessoa física, ambiente de teste, com a chave da conta A | Nasce inativa; a chave não volta para a tela |
| 3.3 | Tente criar uma credencial de teste com uma chave que começa por `$aact_prod_` | Recusa: a chave é de outro ambiente |
| 3.4 | Ative a credencial de pessoa física | Fica ativa. No Asaas (conta A, Integrações → Webhooks) há **um** webhook com o endereço `<dominio>/api/v1/webhooks/pagamentos/asaas/<identificador>` |
| 3.5 | Desative e ative de novo | No Asaas continua **um** webhook (o mesmo, atualizado), com a fila ligada |
| 3.6 | Crie e ative a credencial de pessoa jurídica com a chave da conta B | Uma credencial ativa de cada tipo; um webhook na conta B |

## 4. Emissão por canal

Em Financeiro, abra um lançamento de receita pendente da pessoa fictícia. Com as duas credenciais ativas, a tela
pede o emissor; com uma só, mostra o emissor sem perguntar. Repita a linha 4.1 para o emissor pessoa física e para
o emissor pessoa jurídica.

| # | Situação dos canais | Esperado ao clicar em "Enviar cobrança" |
|---|---|---|
| 4.1 | WhatsApp e e-mail disponíveis | "Cobrança gerada. Veja abaixo o envio por canal."; linha do WhatsApp (na fila) e linha do e-mail (enviado); a mensagem chega no WhatsApp e o e-mail chega com o nome do emissor como remetente; os dois levam o mesmo link `/pagamentos/r/...`, que abre a fatura do Asaas |
| 4.2 | Só e-mail (pessoa sem telefone) | A tela avisa que o WhatsApp não será usado; só a linha do e-mail |
| 4.3 | Só WhatsApp (pessoa sem e-mail) | A tela avisa que o e-mail não será usado; só a linha do WhatsApp |
| 4.4 | Nenhum canal (sem telefone e sem e-mail) | Não há botão de envio; aviso "Não há canal para enviar a cobrança"; **nenhuma** cobrança nasce no Asaas |
| 4.5 | Pessoa sem CPF | Emissão recusada antes de chamar o Asaas |
| 4.6 | Lançamento que já tem cobrança | Não há botão de envio; a tela mostra a cobrança atual e "Limpar cobrança" |

No Asaas, a cobrança de cada emissão aparece na conta do emissor escolhido (A para pessoa física, B para pessoa
jurídica), com a descrição "Serviços — lançamento nº ..." e sem dado clínico. O cliente criado no Asaas tem as
notificações desligadas: o pagador não recebe mensagem do Asaas.

## 5. Pagamento e aviso do Asaas

| # | Passo no Asaas (conta de teste) | Esperado no sistema |
|---|---|---|
| 5.1 | Abra a cobrança da linha 4.1 e use "Confirmar pagamento" (anote se o botão aparece numa cobrança com forma de pagamento a escolher; se não aparecer, pague pela fatura de teste) | Em instantes o lançamento fica pago, com a forma de pagamento informada pelo Asaas; a trilha de auditoria mostra a baixa com origem "webhook" |
| 5.2 | Numa cobrança pendente, registre "recebimento em dinheiro" | Lançamento pago, forma "dinheiro" |
| 5.3 | Deixe uma cobrança vencer (emita com vencimento de hoje e confira no dia seguinte) | Lançamento continua pendente; a tela mostra o status `OVERDUE` |
| 5.4 | Estorne um pagamento já confirmado | O lançamento não é estornado sozinho (continua pago); o evento fica registrado com o aviso "CONFERIR: estorno ou contestação no Asaas" |
| 5.5 | Na conta A, Integrações → Webhooks, veja o histórico de envios | Todas as entregas com resposta 200; fila não interrompida |

Para ver os eventos recebidos (só leitura), no servidor:

    sqlite3 -readonly /var/qion/data/qion.db "SELECT id, credencial_id, evento_id, checkout_id, erro, processado_em FROM pagamento_webhook_eventos ORDER BY id DESC LIMIT 10;"

Cada aviso tratado tem `processado_em` preenchido; `erro` vazio quer dizer tratado sem ressalva.

## 6. Limpar cobrança

| # | Situação | Esperado ao clicar em "Limpar cobrança" |
|---|---|---|
| 6.1 | Cobrança pendente | A cobrança some da lista de cobranças ativas do Asaas e o lançamento fica livre para nova emissão (inclusive pelo outro emissor) |
| 6.2 | Cobrança já paga, antes de o aviso chegar | O lançamento é baixado ("A cobrança já havia sido paga") em vez de limpo |
| 6.3 | Cobrança removida antes, direto no painel do Asaas | O lançamento só é liberado; anote o status que a tela mostrava antes de limpar (esperado: o aviso de remoção deixa `DELETED`) |

## 7. Troca de chave

Com um lançamento pendente com cobrança emitida pela credencial de pessoa física (conta A):

| # | Passo | Esperado |
|---|---|---|
| 7.1 | Troque a chave por outra chave **da conta A** (gere uma nova no Asaas) | Troca aceita |
| 7.2 | Tente trocar pela chave **da conta B** | Recusa: "A chave informada é de outra conta do Asaas..." |
| 7.3 | Limpe a cobrança do lançamento e repita o 7.2 | Troca aceita; a credencial é desligada e pede nova ativação, que registra o webhook na conta B |

## 8. Premissas a anotar

Cada linha foi assumida nos prompts sem prova contra o Asaas ou a Brevo reais. Anote "confirmada" ou o que
aconteceu.

| # | Premissa | Onde aparece | Passo que prova |
|---|---|---|---|
| H1 | As listas do Asaas (clientes por CPF, webhooks da conta) vêm no campo `data` | cadastro do cliente e registro do webhook | 3.4 e 4.1 |
| H2 | Recebimento em dinheiro chega como status `RECEIVED_IN_CASH` ou forma `RECEIVED_IN_CASH` | baixa com forma "dinheiro" | 5.2 |
| H3 | Ativar de novo atualiza o webhook do mesmo endereço em vez de criar outro | registro do webhook | 3.5 |
| H4 | O Asaas responde 404 à consulta de uma cobrança de outra conta | troca de chave conferida | 7.2 |
| H5 | A cobrança removida volta com o campo `deleted` verdadeiro | limpar cobrança e status `DELETED` | 6.1 e 6.3 |
| H6 | A Brevo aceita nome de remetente diferente do cadastrado | e-mail da cobrança | 4.1 |
| H7 | No ambiente de teste existe "Confirmar pagamento" para cobrança com forma a escolher | pagamento de teste | 5.1 |
| H8 | Aviso de uma cobrança que a conta não conhece (consulta 404) deixa o status `NOT_FOUND` no lançamento; confirme se esse é o comportamento desejado | webhook do Asaas | só se acontecer; anote o caso |
| H9 | Chave antiga do Asaas, sem o prefixo `$aact_`, ainda existe? | conferência do ambiente da chave | anote se a conta de teste mostra alguma |
| H10 | A busca `GET /v3/payments?externalReference=` acha a cobrança pela referência gravada na criação (item 25.3) | cobrança criada sem resposta | consulta manual, com a chave de teste, da referência de uma cobrança emitida no 4.1 |

## 9. Encerrar

1. Guarde o resultado (passo a passo e a tabela da seção 8) junto do item do backlog que pediu a homologação.
2. Decida se o servidor de homologação fica com a cobrança ligada; para desligar, siga o fim da seção 2.
3. Em cliente: a cobrança só é ligada (seção 2, no servidor do cliente) depois deste roteiro sem divergência e de
   o cliente ter a própria conta no Asaas, no ambiente de produção.
