# Especificação Oficial — Gestão de Tipos de Mensagens WhatsApp (Mensageria QiON)

**Status:** proposta para análise (substitui, quando aprovada, o rascunho `mensageria_templates_whatsApp.md`)
**Complementa:** `especificacao_template_whatsapp.md` (estrutura de templates Meta) e `especificacao_documentos_mensagem_fila.md` (envio de documentos)
**Data:** 2026-07-28 · **Base de código auditada:** v1.35.0

---

## 1. Visão geral

Todo envio de WhatsApp no QiON passa pela fila assíncrona `mensagem_fila`, processada pelo dispatcher (`app/whatsapp/dispatcher.py`), com verificação obrigatória de opt-in LGPD (`optin_manager`) e integração à Meta Cloud API (`api_client.py`, Graph API `v25.0`). Mensagens são de dois **tipos de transporte**:

- `template` — template HSM aprovado pela Meta (obrigatório fora da janela de 24 h);
- `texto` — texto livre, entregue apenas dentro da janela de atendimento de 24 h da Meta.

Esta especificação introduz o conceito de **finalidade** como o tipo de negócio da mensagem — visível ao utilizador com label amigável — e o distingue do tipo de transporte, que passa a ser um detalhe interno derivado automaticamente. A finalidade relaciona cada fluxo do QiON a um template aprovado pela Meta via campo `wapp_templates.finalidade`.

---

## 2. Catálogo canônico de finalidades (vinculante)

As 9 finalidades abaixo são o conjunto completo e fechado. Os labels são **canônicos** e devem ser exibidos em **todas** as telas onde a finalidade aparecer (lista de templates, formulário de nova mensagem, modal de envio de documentos, detalhe da mensagem na fila).

| # | Chave (`finalidade`) | Label canônico | Categoria Meta | Transporte |
|---|---|---|---|---|
| 1 | `confirmacao_agendamento` | Envio de Confirmação do Agendamento | UTILITY | template |
| 2 | `lembrete_consulta` | Envio de Lembrete de Atendimento | UTILITY | template |
| 3 | `envio_documento` | Envio de Documento sem Aceite | UTILITY | template |
| 4 | `envio_documento_aceite` | Envio de Documento com Aceite | UTILITY | template |
| 5 | `mensagem_resposta` | Envio de Resposta na Janela de 24 horas da Meta | — (conversacional) | texto |
| 6 | `mensagem_livre` | Envio de Mensagem com Texto Livre | UTILITY | template (ou texto se janela ativa) |
| 7 | `enviar_nova_senha` | Envio de Nova Senha | AUTHENTICATION | template |
| 8 | `enviar_convite` | Envio de Convite para Usuário | UTILITY | template |
| 9 | `recuperar_senha` | Recuperação de Senha | AUTHENTICATION | template |

**Regras estruturais:**

- A UNIQUE parcial `uq_wapp_tpl_finalidade` (migration 042) permanece: **uma finalidade → no máximo um template**. Um template sem finalidade (`NULL`) é permitido.
- Apenas templates `status = 'APPROVED'` podem receber finalidade (`services/mensageria.py:atualizar_finalidade_template`).
- `mensagem_resposta` **não exige template** aprovado (transporte `texto` dentro da janela), mas consta do catálogo para rotulagem e rastreio na fila.
- Fonte única dos labels: constante Python (dict `FINALIDADE_LABELS`) exposta ao Jinja2 como global/filtro — proibido duplicar labels em templates HTML (hoje há três grafias divergentes; ver §4.2).

---

## 3. Estado atual verificado (evidências)

### 3.1 Modelo de dados

- `wapp_templates.finalidade` com CHECK restrito a **apenas 3 valores** — `confirmacao_agendamento`, `lembrete_consulta`, `envio_documento` (`app/migrations/042_wapp_templates_finalidade.sql:21-25`). As outras 6 finalidades **não existem** no banco.
- `mensagem_fila.tipo` aceita apenas os transportes `texto`/`template` (`app/schemas/mensageria/__init__.py:26-38`). Não há coluna de finalidade na fila — a finalidade de uma mensagem enviada não é rastreável.

### 3.2 Fluxos implementados por finalidade

| Finalidade | Estado atual | Evidência |
|---|---|---|
| `confirmacao_agendamento` | Implantada: enfileirada na criação do agendamento e no reenvio manual, via template da finalidade. **Bug crítico: enviada com `componentes: []` — nenhuma variável é preenchida** (template Meta com `{{n}}` falha no envio). | `repositories/atendimento.py:413-451`; `services/atendimento.py::enfileirar_mensagens_agendamento` |
| `lembrete_consulta` | Implantada (scheduler diário 08:00 + reenvio manual). **Mesmo bug: `componentes: []`.** | `whatsapp/scheduler.py:82-94` |
| `envio_documento` | Implantada: modal do documento; template da finalidade vem apenas **pré-selecionado como default** — o select lista **todos** os aprovados. Variáveis: só 2 params (nome, título). | `routers/documentos.py:602-608`; `services/mensageria.py:19-46` |
| `envio_documento_aceite` | **Inexistente.** Nenhum fluxo de aceite; o webhook não processa botões (§3.3). | — |
| `mensagem_resposta` | **Inexistente como finalidade.** Botão "Responder" em Mensagens Recebidas apenas pré-preenche `/mensageria/fila/nova?numero=…&pessoa_id=…`; sem validação de janela de 24 h. | `partials/mensageria/mensagens_recebidas_lista.html:37-38` |
| `mensagem_livre` | **Inexistente como finalidade.** Formulário Nova Mensagem expõe transporte cru "Tipo: Texto/Template". | `templates/mensageria/fila/form.html:81-87` |
| `enviar_nova_senha` | **Fora da fila:** texto gerado para o admin **copiar/colar** manualmente. *(Superado em 2026-09-10/11 — código de verificação via template `AUTHENTICATION`, enfileirado via WhatsApp; ver §4.6.)* | `routers/identity_usuarios.py:396-409` (`_MENSAGem_NOVA_SENHA`, linhas 30-35) |
| `enviar_convite` | **Fora da fila:** idem, mensagem de boas-vindas com link para cópia manual. *(Superado em 2026-09-10 — enfileiramento via WhatsApp implementado; ver §4.6.)* | `routers/identity_usuarios.py:23-28,60-64`; `routers/pessoas.py:258-278` |
| `recuperar_senha` | Enfileirada como **`tipo='texto'` (texto livre)** com a senha temporária — fora da janela de 24 h **não é entregue** pela Meta. Fluxo silenciosamente quebrado para o caso de uso principal (usuário que não conversa com o número da clínica). *(Superado em 2026-09-10/11 — código de verificação via template `AUTHENTICATION`, sem fallback de texto livre; ver §4.6.)* | `services/identity.py:105-142`; `repositories/identity.py:196-209` |

### 3.3 Lacunas transversais

1. **Webhook não processa interatividade:** `webhook_handler.py:73-102` grava apenas mensagens `text/image/audio/video/document`. Cliques em quick reply ("Confirmar Presença", "Concordar") chegam como `type='button'` e são gravados sem conteúdo e sem qualquer efeito — o status do agendamento **nunca** muda para `confirmado` por botão, e não existe registro de aceite de documento.
2. **Nenhum controle da janela de 24 h:** não há verificação, em nenhuma camada, de que uma resposta está dentro da janela (o único vestígio é um aviso estático no formulário — `fila/form.html:89-91`).
3. **Erro 409 sem tratamento na UI:** `POST /mensageria/templates/{id}/finalidade` devolve HTML de alerta com status 409 (`routers/mensageria.py:653-658`), mas o HTMX 1.9 **não faz swap de respostas 4xx por padrão** — o utilizador não vê nada e o select fica dessincronizado do banco.
4. **Labels divergentes:** a lista de templates usa "Confirmação de agendamento"/"Lembrete de consulta"/"Envio de documento" (`partials/mensageria/template_linha.html:28-41`); o formulário da fila deriva o label por `replace('_',' ')|title` (`fila/form.html:104`); o modal de documentos exibe só o nome técnico do template Meta (`partials/documentos/modal_enviar_whatsapp.html:44-51`).
5. **Divergência na regra de fim de semana do lembrete:** o código **recua** para o dia útil anterior às 12:00 (`scheduler.py:66-80`) — ex.: atendimento segunda 09:00 → lembrete **sexta 12:00** (≈68 h antes, tornando incorreto um texto "amanhã"). O comportamento pretendido é enviar **no próprio dia não útil após 12:00** (domingo 12:01). Ver D4.
6. **Regras de reenvio manual divergentes:** confirmação reenviável sem restrição de horário (status `agendado`/`confirmado`); lembrete apenas entre 1 h e 24 h antes (`services/atendimento.py:503-546`). A regra pretendida de ocultar o botão após `T−1h` vale para ambos. Ver D5.

---

## 4. Especificação normativa

### 4.1 Migration — expansão do CHECK de finalidade

Nova migration (recriação de tabela no padrão `027_prontuarios_multi.sql`; confirmar próximo número livre após a 057) ampliando o CHECK de `wapp_templates.finalidade` para os 9 valores do §2, preservando dados, índices (`idx_wapp_tpl_nome`, `idx_wapp_tpl_status`, `uq_wapp_tpl_finalidade`) e `PRAGMA foreign_key_check`.

Adicionalmente (D2): coluna `mensagem_fila.finalidade TEXT NULL` com o mesmo CHECK, para rastreio da finalidade de cada mensagem na fila e nas telas de detalhe.

### 4.2 Labels canônicos em todas as telas

- Dict único `FINALIDADE_LABELS` em módulo Python de constantes da mensageria; exposto ao Jinja2 (filtro `finalidade_label`).
- Telas afetadas: `partials/mensageria/template_linha.html` (select de finalidade passa a listar as 9 opções com labels canônicos), `mensageria/fila/form.html`, `mensageria/fila/detalhe.html`, `partials/documentos/modal_enviar_whatsapp.html`, listagens da fila.
- No select de vinculação, exibir também o nome técnico do template Meta para correlação (ex.: "Envio de Documento sem Aceite — `envio_documento`").

### 4.3 Vinculação de finalidade em `/mensageria/templates/`

- Select com as 9 finalidades (menos `mensagem_resposta`, que não usa template — ver §2) + "(nenhuma)".
- **Validação de contrato no ato da vinculação (D3):** ao vincular, o service compara a quantidade de placeholders `{{n}}` do BODY do template com o contrato de variáveis da finalidade (§4.7). Divergência → `ValueError` com mensagem acionável (nome do template, contagem encontrada/exigida e a lista ordenada de variáveis do contrato).
- **Padrão canônico de erro da tela (correção retroativa, `docs/archive/prompt_fix_mensageria_finalidade_422.md`, 2026-07-28):** **todo** caminho de erro do endpoint em HTML — contrato divergente, template não aprovado, template inexistente e conflito de finalidade duplicada — responde **200 com a lista inteira re-lida do estado real do banco + alerta OOB** em `#templates-alertas` (`partials/mensageria/alerta_templates.html`, parametrizado por `mensagem`/`variante`; vazio no sucesso, limpando qualquer alerta anterior). Nunca 4xx em HTML — o HTMX 1.9 descarta essas respostas por padrão (o mesmo defeito que motivou a correção original do 409 se aplicava, sem correção, ao `ValueError`). Os status semânticos (404/422/409) são preservados **apenas** para chamadas com `Accept: application/json`, com corpo `{"erro": msg}`.
- **Lista inteira na resposta (item 3.54, 2026-11-24):** vincular finalidade e excluir respondem com `partials/mensageria/templates_lista.html` inteiro + o alerta OOB, com `HX-Retarget: #templates-lista` e `HX-Reswap: innerHTML` (mesmo padrão dos anexos do atendimento, `app/routers/atendimento.py`). A resposta antiga começava pela `<tr>` da linha: o htmx 1.9.12 monta esse HTML dentro de `<table><tbody>`, descarta o `<div>` do alerta, a troca falha (`htmx:swapError`) e a tela fica parada em "Salvando…".
- **Prevenção na UI:** a tabela exibe a contagem de variáveis do BODY por template; o select desabilita, com sufixo explicativo no rótulo, as finalidades cujo contrato diverge da contagem do template — exceto "(nenhuma)" e a finalidade já vinculada, sempre habilitadas (para permitir desvincular mesmo que uma resincronização torne o vínculo atual incompatível).

### 4.4 Modal "Enviar via WhatsApp" (documentos)

- O select de template é **substituído por um select de finalidade** com exatamente duas opções: "Envio de Documento sem Aceite" e "Envio de Documento com Aceite" — cada uma habilitada somente se houver template vinculado à respectiva finalidade.
- Sem nenhuma das duas finalidades configurada → alerta orientando a configuração em `/mensageria/templates/` e botão "Enviar" desabilitado (padrão atual do modal, `modal_enviar_whatsapp.html:52-56,70`).
- O backend (`documentos.py` POST de envio) passa a receber `finalidade` e resolver o template via `buscar_template_por_finalidade` — o nome do template deixa de trafegar no form (fecha também o desvio de o utilizador escolher template de outra finalidade).

### 4.5 Nova Mensagem (`/mensageria/fila/nova`) e Resposta

- **Campo "Tipo" deixa de expor `texto`/`template`.** O transporte é derivado automaticamente; o utilizador vê a **finalidade**:
  - Acesso direto (Nova Mensagem): finalidade fixa e somente leitura **"Envio de Mensagem com Texto Livre"** (`mensagem_livre`). Usa o template vinculado à finalidade `mensagem_livre` (transporte `template`); o texto digitado pelo operador alimenta a variável de conteúdo (§4.7). Sem template vinculado → bloqueio com orientação.
  - Acesso via "Responder" de Mensagens Recebidas: finalidade fixa **"Envio de Resposta na Janela de 24 horas da Meta"** (`mensagem_resposta`), transporte `texto`.
- **Controle da janela de 24 h (novo, obrigatório):** validação **no service** (não apenas na UI): `mensagem_resposta` só é aceita se a última linha de `wapp_mensagens_recebidas` daquele número tiver `criado_em >= agora − 24h`. Fora da janela → 422 com mensagem clara e sugestão de usar `mensagem_livre`. O botão "Responder" da tela de Mensagens Recebidas fica oculto/desabilitado quando a mensagem já está fora da janela.
- O aviso estático atual sobre a janela (`fila/form.html:89-91`) é substituído por esse comportamento ativo.

### 4.6 Fluxos de identidade migram para a fila com template

- `recuperar_senha`: substituir o texto livre (`inserir_mensagem_recuperacao`) por envio via template da finalidade `recuperar_senha` (senha temporária como variável). Mantém o modelo atual de **senha temporária + `requer_troca_senha = 1`** (sem página de token nesta fase — D7). Mantida a exibição do telefone mascarado na confirmação da UI.
- `enviar_nova_senha` (admin, `/identity/usuarios/{id}` e Tornar Usuário): além do texto para cópia manual (mantido como fallback quando não há WhatsApp configurado ou telefone), enfileirar automaticamente via template da finalidade quando houver telefone + opt-in.
- `enviar_convite` (`/identity/usuarios/convites`): **divergência da implementação (decisão do usuário, 2026-07-28)** — `convites_usuario` não guarda telefone do convidado (o convite é só por e-mail); sem telefone não há como enfileirar via WhatsApp. Implementado apenas o link para cópia manual (comportamento já existente, inalterado). Adicionar telefone ao convite (migration + campo no formulário) fica como trabalho futuro, fora desta fase.

> **Atualização (2026-09-10, `prompt_correcao_enviar_convite_whatsapp.md`, commits `762a16f`/`012c7fa`).** A divergência acima foi superada: `convites_usuario` passou a guardar telefone do convidado, coletado no formulário de criação do convite (`POST /identity/usuarios/convite`). O administrador pode agora disparar o envio via WhatsApp explicitamente por convite pendente (`POST /identity/usuarios/convites/{id}/enviar-whatsapp`, `app/services/identity_usuarios.py::enviar_convite_whatsapp`), que enfileira a mensagem via template quando há telefone e template vinculado à finalidade — mesmo padrão de validação dos demais fluxos desta seção. Diferente de `enviar_nova_senha`, o envio **não** é automático na criação do convite; é uma ação explícita do administrador. O link para cópia manual continua disponível na mesma tela como alternativa.

> **Atualização (2026-09-10/11, Ciclo 6 — `prompt_redesenhar_senha_whatsapp_codigo_verificacao_nucleo.md`
> commit `1517973` e `prompt_redesenhar_senha_whatsapp_codigo_verificacao_rotas_telas_docs.md`).**
> A Meta reclassificou o template `enviar_nova_senha` de `UTILITY` para `AUTHENTICATION` (corpo
> fixo de 1 variável + botão "Copiar código" — proíbe o formato antigo de 2 variáveis com a senha
> real em texto puro). Os modelos descritos acima ("senha temporária + `requer_troca_senha`" e o
> texto de cópia manual como fallback) foram substituídos por um **código de verificação de 6
> dígitos, TTL de 10 minutos**: `enviar_nova_senha` (admin) passa a ser um único botão/ação
> (`POST /identity/usuarios/{id}/enviar-codigo-verificacao`,
> `app/services/identity_usuarios.py::enviar_codigo_verificacao_admin`) que nunca mais gera nem
> exibe senha em texto puro; `recuperar_senha` (self-service) ganhou uma 2ª etapa
> (`POST /identity/recuperar-senha/confirmar`) para o usuário inserir o código e definir a senha
> nova, com sessão criada imediatamente no sucesso. Nenhum dos dois fluxos degrada mais para texto
> livre — `inserir_mensagem_recuperacao` foi removida do código.

> **Atualização (17/11/2026, item 1.21 do painel "Backlog Achados de Uso"; tela da v1.65.0).** O
> código também é usado na tela `GET /identity/recuperar-senha/codigo`: a pessoa informa o e-mail,
> o código e a senha nova, sem o `token` do pedido de "Esqueceu a senha?". É ali que se usa o código
> pedido pelo administrador ("Tornar usuário" e "Enviar código de verificação"); a tela de login tem
> o link "Já tenho um código". O código pode chegar por WhatsApp ou por e-mail, e a confirmação
> continua em `POST /identity/recuperar-senha/confirmar`.

- Sem template vinculado à finalidade → os fluxos degradam para o comportamento atual (cópia manual), nunca falham — **exceto `enviar_nova_senha`/`recuperar_senha`, que bloqueiam com erro (sem fallback de texto puro) desde o redesenho acima.**
- `enviar_nova_senha`/`recuperar_senha` para número sem consentimento de WhatsApp → o código vai por e-mail, como nos casos sem modelo ou sem telefone válido (item 25.1 do painel "Backlog QiON", 16/12/2026).

### 4.7 Variáveis dinâmicas — contrato canônico por finalidade

**Modelo (responde à dúvida 7):** o **texto** da mensagem, com os placeholders `{{1}}…{{n}}`, é definido e aprovado **na Meta** (WhatsApp Manager). O QiON preenche os placeholders **por posição**, montando `componentes` no momento do enfileiramento — hoje isso é feito em código, sem configuração pelo utilizador, e **incompleto** (§3.2). Esta especificação mantém o preenchimento em código, mas o torna **contratual, completo e validado**: cada finalidade tem uma lista fixa e ordenada de variáveis (abaixo), documentada na própria tela de templates (tooltip/ajuda), e a vinculação template↔finalidade valida a contagem de `{{n}}` (§4.3). Uma UI de mapeamento configurável fica explicitamente **fora de escopo** desta fase.

| Finalidade | Variáveis (ordem posicional) | Componentes extras |
|---|---|---|
| `confirmacao_agendamento` | 1 Nome do paciente · 2 Data/hora do atendimento · 3 Nome do profissional · 4 Endereço da clínica (PJ ativa ou PF do administrador ativo) | — |
| `lembrete_consulta` | idem 1-4 | 1 quick reply "Confirmar Presença" |
| `envio_documento` | 1 Nome da pessoa · 2 Título do documento · 3 Nome do profissional · 4 Nome da clínica | HEADER document (PDF anexado via upload de mídia — mecanismo atual do dispatcher) |
| `envio_documento_aceite` | idem 1-4 | HEADER document + quick reply "Concordar" |
| `mensagem_livre` | 1 Nome da pessoa · 2 Conteúdo digitado pelo operador · 3 Nome do profissional · 4 Nome da clínica | — |
| `enviar_nova_senha` | 1 Código de verificação | botão "Copiar código" (AUTHENTICATION) |
| `enviar_convite` | 1 E-mail do convidado | botão URL dinâmica (sufixo = token do convite) |
| `recuperar_senha` | 1 Código de verificação | botão "Copiar código" (AUTHENTICATION) |
| `mensagem_resposta` | — (texto livre) | — |

**Correção obrigatória dos fluxos existentes:** `confirmacao_agendamento`/`lembrete_consulta` passam a montar os 4 parâmetros no enfileiramento (dados do agendamento, profissional e PJ/PF ativa) em vez de `componentes: []`; `envio_documento` passa de 2 para 4 parâmetros (`services/mensageria.py:_montar_componentes`).

### 4.8 Interatividade via webhook (novo)

- `webhook_handler._processar_mensagens` passa a tratar `type='button'` (e `interactive/button_reply`), correlacionando pelo `context.id` (WAMID da mensagem original em `mensagem_fila`):
  - Resposta ao template de `lembrete_consulta` → transição `agendado → confirmado` do agendamento vinculado, com auditoria. Clique após `data_hora_inicio` → ignorado com registro em `wapp_audit_log` (página web de expiração: fora de escopo nesta fase — D6).
  - Resposta ao template de `envio_documento_aceite` → registro de aceite **imutável** (timestamp, WAMID, número) vinculado ao documento, com auditoria — base de não repúdio. Novo estado/flag no documento a definir na implementação (sem alterar a máquina de status `rascunho→finalizado→assinado→cancelado`).
- Cliques em botão continuam sendo gravados em `wapp_mensagens_recebidas` (payload cifrado LGPD, como hoje).

### 4.9 Regras de agendamento e reenvio (consolidadas)

- **Confirmação:** disparo imediato na criação do agendamento (comportamento atual, `services/atendimento.py::enfileirar_mensagens_agendamento`).
- **Lembrete:** D-1 no mesmo horário; se D-1 cair em sábado/domingo/feriado (`calendario`), envio **no próprio D-1 às 12:01** (D4 — corrige o recuo atual para dia útil anterior).
- **Reenvio manual (confirmação e lembrete):** botão visível e ativo apenas enquanto `agora ≤ início − 1h`; após, oculto (D5 — unifica as duas regras atuais divergentes).
- Cancelamento/desmarcação/falta/remarcação cancela mensagens pendentes do agendamento (`services/atendimento.py::transicionar_status`).
- **Atendimento perto ou no passado (item 25.2 do painel "Backlog QiON", 16/12/2026):** atendimento que já começou não põe nada na fila. Se a hora do lembrete já passou, sai só a confirmação; sem modelo de confirmação ligado (ou na importação), o lembrete sai na hora.
- **Conferência na hora do envio (item 25.2):** o despachante cancela, com o motivo, a confirmação e o lembrete de atendimento que já começou ou que não está mais `agendado` nem `confirmado`. As outras finalidades não têm prazo.
- **Reforço das 8h (item 25.2):** não recria o lembrete cancelado à mão na fila; o cancelado pela situação do atendimento ou por falta de consentimento pode voltar.
- Rate limiting, retry e opt-in: inalterados (dispatcher/retry_policy/optin_manager).

### 4.10 Mídia recebida

- **Onde fica:** o webhook só grava o identificador da mídia (`midia_id`, `midia_mime`, `midia_nome`, `midia_situacao = 'pendente'` em `wapp_mensagens_recebidas`, migration 082) e responde à Meta na hora; nunca baixa o arquivo. O arquivo vai para `uploads_wapp/AAAA-MM/` dentro da pasta de dados (`pasta_quion()`), com o caminho relativo em `midia_caminho`; entra no backup diário e no B2 (`deploy/backup.sh`).
- **Quem baixa:** o loop `app.whatsapp.midias.iniciar_loop_midias`, a cada 30 s e só com o gate livre. Pede `GET /<id da mídia>` à Meta, confere tamanho e `sha256` e baixa a `url` com o token; até 100 MB por arquivo. Na instalação, o mesmo ciclo preenche o `midia_id` das mídias recebidas nos últimos 7 dias a partir do `payload_raw`.
- **Prazo e novas tentativas:** a Meta guarda a mídia por 7 dias. Falha de download repete com espera de 2^N minutos (limite de 6 horas); passados 7 dias sem baixar, a situação vira `expirada` e o chat mostra "Arquivo indisponível". Arquivo grande demais ou id ausente no payload vira `falhou`.
- **Retenção:** o arquivo dura o mesmo que a mensagem, 90 dias; a limpeza diária (`executar_purge_lgpd`) apaga a linha e o arquivo. A cópia no B2 não é apagada: o `deploy/backup.sh` nunca apaga no B2 (Fase 7.1 de `docs/runbook_deploy_producao_beta.md`), e a mídia de `uploads_wapp/` fica em `arquivos/uploads_wapp/` como as outras pastas clínicas. O prazo de guarda do B2 é decidido à parte, na política de retenção.
- **Rota e exibição:** `GET /mensageria/chat/midia/{id}`, com login e a mesma permissão do chat (administrador e colaborador), `Cache-Control: private, no-store` e fora do service worker. Áudio e vídeo abrem com tocador, imagem em miniatura que abre ampliada, documento como link com o nome; sempre há o link "Baixar". Só os tipos da lista segura de `midias.py` abrem na página; qualquer outro vai como download.
- **Fora do escopo:** figurinha (`sticker`, gravada como `unknown`) e mídia enviada pelo chat.

---

## 5. Respostas às dúvidas registradas

1. **Finalidades incompletas** — confirmado: só 3 das 9 existem no CHECK e nas telas; 4 fluxos nem passam pela fila com template (§3.2). Resolvido por §4.1, §4.3 e §4.6.
2. **Labels amigáveis** — hoje há 3 grafias divergentes (§3.3-4). Resolvido pelo catálogo canônico (§2) + fonte única (§4.2).
3. **Modal de documentos lista todos os templates** — confirmado (`documentos.py:606`). Resolvido por §4.4.
4. **Controle da janela de 24 h** — **não existe** hoje; a tela é `/mensageria/mensagens-recebidas/` (template `mensageria/mensagens-recebidas/index.html` + partial `mensagens_recebidas_lista.html`), cujo botão "Responder" apenas pré-preenche o formulário de Nova Mensagem; **não** é possível criar mensagem com finalidade `mensagem_resposta` (a finalidade não existe). Resolvido por §4.5.
5. **Campo "Tipo" com `texto`/`template`** — confirmado; são os tipos de **transporte**, indevidamente expostos ao utilizador. Resolvido por §4.5 (finalidade obrigatória `mensagem_livre` fora do fluxo de resposta).
6. **Erro 409 sem tratamento** — causa-raiz: HTMX 1.9 não faz swap de 4xx; o alerta devolvido pelo router nunca é exibido (§3.3-3). Resolvido por §4.3.
7. **Configuração dos textos e variáveis** — textos definidos na Meta; QiON preenche por posição, em código, sem configuração do utilizador — e hoje de forma incompleta (confirmação/lembrete enviam **zero** parâmetros; documento envia 2). Resolvido pelo contrato canônico validado (§4.7): o utilizador "configura" criando o template na Meta exatamente com as variáveis do contrato da finalidade e vinculando-o em `/mensageria/templates/`, onde a contagem é validada.

---

## 6. Decisões (confirmadas em 2026-07-28 — implementar conforme abaixo)

| # | Decisão confirmada |
|---|---|
| D1 | Migration amplia o CHECK de `wapp_templates.finalidade` para os 9 valores do §2. |
| D2 | Nova coluna `mensagem_fila.finalidade` (NULL-ável, mesmo CHECK) para rastreio por mensagem. |
| D3 | Contrato fixo de variáveis por finalidade + validação de contagem de `{{n}}` na vinculação. **Sem** UI de mapeamento nesta fase. |
| D4 | Lembrete com D-1 em dia não útil: enviar no **próprio D-1 às 12:01** (corrige o recuo atual para o dia útil anterior). |
| D5 | Reenvio manual (confirmação **e** lembrete) permitido apenas enquanto `agora ≤ início − 1h`; botão oculto após o limite. |
| D6 | **Sem** página web de expiração nesta fase: clique em "Confirmar Presença" após o horário do atendimento é ignorado com registro em `wapp_audit_log`. |
| D7 | `recuperar_senha` mantém o modelo de **senha temporária + `requer_troca_senha`** (sem link/token de 15 min nesta fase), migrando o transporte para template. |
| D8 | `envio_documento`/`envio_documento_aceite` continuam com **PDF anexado** (HEADER document); sem link temporário de 30 dias nesta fase. |
| D9 | Ciclo 6 (2026-09-10): `recuperar_senha` migrou de senha temporária para código de verificação de 6 dígitos com TTL de 10 minutos, por reclassificação `AUTHENTICATION` pela Meta — ver Prompt A (commit `1517973`) e este prompt. |

**Prompt executável:** `docs/archive/prompt_mensageria_tipos_mensagem.md`.

---

## 7. Critérios de aceite (resumo)

- [x] CHECK de finalidade com 9 valores; UNIQUE parcial preservada; dados migrados sem perda.
- [x] Labels canônicos idênticos em todas as telas, a partir de fonte única.
- [x] `/mensageria/templates/`: 8 finalidades vinculáveis, validação de contrato de variáveis, conflito exibido de forma amigável (sem 409 silencioso).
- [x] Modal de documentos: apenas as duas finalidades de documento, resolvidas no backend por finalidade.
- [x] Nova Mensagem: finalidade `mensagem_livre` fixa; resposta só via Mensagens Recebidas com janela de 24 h validada no service.
- [x] Confirmação/lembrete/documento enviados com todos os parâmetros do contrato (nenhum `componentes: []`).
- [x] Webhook processa "Confirmar Presença" (`agendado → confirmado`) e "Concordar" (registro de aceite auditável).
- [x] `recuperar_senha` e `enviar_nova_senha` enfileirados via template quando configurado, com fallback de cópia manual. `enviar_convite` **não** foi enfileirado via WhatsApp nesta fase — ver divergência registrada em §4.6 (sem telefone do convidado no schema atual). *(Superado em 2026-09-10 — `enviar_convite` também passou a ser enfileirado via WhatsApp, como ação explícita do administrador; ver nota em §4.6.)*

  > **Atualização (2026-09-11) — Superado:** desde o redesenho `AUTHENTICATION` do Ciclo 6
  > (Prompt A, commit `1517973`; Prompt B, commits `ed50a70`/`588e6a9`/`6e70057`), `recuperar_senha`
  > e `enviar_nova_senha` **não têm mais fallback de cópia manual** — quando não há template
  > aprovado vinculado à finalidade ou o telefone é inválido, a operação bloqueia com erro
  > (`ValueError`), sem nunca expor a senha/código fora do WhatsApp. Ver
  > `especificacao_template_whatsapp.md` §6.6/§6.7.
- [x] D5 aplicada: reenvio manual (confirmação e lembrete) permitido apenas enquanto
  `agora ≤ início − 1h`; botão oculto após o limite.
- [x] D4 aplicada: lembrete com D-1 em dia não útil enviado no próprio D-1 às 12:01 (nunca recua ao
  dia útil anterior) — cálculo único em `services/atendimento.py::_calcular_agendado_para_lembrete`,
  usado no enfileiramento imediato, no reenvio manual e no scheduler de reforço.
- [x] Mensagens de agendamento canceladas em cancelamento/desmarcação/falta.
- [x] Suíte `pytest` verde (padrões canônicos de testes) e `python scripts/check_conformance.py` com saída 0.
