# Manual — Implantação do WhatsApp Business (QiON), por Cliente

**Contexto:** primeiro app já criado — `qion-wapp-api` (ID `1302361691523384`), modo **Em desenvolvimento** — é o app do cliente-piloto; cada cliente seguinte cria o seu próprio, do zero. Este manual cobre o ciclo completo por cliente: as etapas no painel da Meta (que exigem interação humana por KYC/segurança e não são automatizáveis) **e** o cadastro final dentro do próprio QiON, feito manualmente pelo administrador de cada cliente — decisão confirmada em 2026-07-10 (ver `docs/parecer_tecnico_whatsapp_implantacao_multicliente.md`, Parte 2).

**Fontes oficiais consultadas (julho/2026):**
- [WhatsApp Cloud API — Get Started](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started) — fluxo de negócio único (aplicável a este modelo)
- [Access Tokens Guide — Meta for Developers](https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens/)
- [Get Started — WhatsApp Business Management API](https://developers.facebook.com/docs/whatsapp/business-management-api/get-started/)
- [Webhooks — visão geral](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview) — consultada em outubro/2026: o campo `messages` traz as mensagens recebidas e o status das mensagens enviadas; sem resposta HTTP 200, a Meta reenvia a notificação por até 7 dias.
- [Criar o endpoint do webhook](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint) — consultada em outubro/2026: o cabeçalho `X-Hub-Signature-256` é o HMAC-SHA256 do corpo da notificação, calculado com a **Chave Secreta do Aplicativo** (*App Secret*).
- [Webhook overrides](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/override/) — consultada em novembro/2026: endereço de webhook próprio por número (`POST /<PHONE_NUMBER_ID>` com `webhook_configuration`), conferência por `GET /<PHONE_NUMBER_ID>?fields=webhook_configuration` e ordem de busca número → conta (WABA) → app; os avisos de modelos de mensagem e da conta vão sempre ao endereço do app.
- [Business-scoped user IDs](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids) — consultada em novembro/2026: nome de usuário do número (regras de formato, reserva por `POST /<PHONE_NUMBER_ID>/username`, conferência por `GET`, status `reserved`/`approved`, campo de webhook `business_username_updates`) — Etapa 10

> **Nota sobre validade:** o painel da Meta muda de layout com frequência. Os nomes de menu abaixo são os vigentes em julho/2026; se algo não bater exatamente, procure pelo termo em **negrito** — a função é estável mesmo quando o rótulo muda.

---

## Modelo adotado — independência total por cliente, cadastro 100% manual

Cada cliente QiON possui **instalação, ambiente, banco de dados, aplicativo Meta, número e credenciais de WhatsApp próprios** — sem nenhuma camada compartilhada entre clientes, nem do lado da Meta nem do lado QiON. Todas as etapas abaixo se repetem integralmente para cada cliente novo, e o próprio administrador do cliente (ou quem o auxilie) as executa até o fim, incluindo o cadastro dentro do QiON pela tela já existente `/identity/configuracoes/whatsapp` — **não há script ou automação envolvida em nenhum ponto deste fluxo.**

Essa independência simplifica a aprovação na Meta: como cada app só acessa o WABA da própria empresa dona do app (nunca WABAs de terceiros), **não se aplica** o processo de *Advanced Access*/App Review de Solution Provider — ver nota na Etapa 4.

**Cliente com várias unidades:** quando um cliente tem mais de uma instância QiON (uma por unidade, cada uma com servidor e banco próprios), as unidades desse cliente usam **um só app Meta e uma só conta WhatsApp Business (WABA)**, com **um número por unidade**, e o webhook é apontado **por número**, cada um para a sua unidade (Etapa 8, seção “Vários números no mesmo app”). A independência entre clientes diferentes não muda.

---

## Etapa 1 — Criar o Portfólio de Negócios (Business Portfolio) do cliente

1. Acesse [business.facebook.com](https://business.facebook.com/) com uma conta que tenha (ou possa receber) papel de administrador no negócio do cliente.
2. Se o cliente ainda não tiver um portfólio de negócios, crie um: **Configurações do Negócio** → **Contas** → **Negócios** → **Criar Negócio**. Preencha a razão social, CNPJ e site do **cliente**.
3. Crie um novo app em [developers.facebook.com/apps](https://developers.facebook.com/apps/) para este cliente (não reaproveitar `qion-wapp-api`, que é o app do primeiro cliente/piloto) → **Configurações do App** → **Básico** → vincule o campo **Negócio** ao portfólio criado no passo 2.

## Etapa 2 — Verificação da Empresa (Business Verification)

Obrigatória para sair do modo desenvolvimento e enviar mensagens fora da lista de números de teste.

1. No **Business Portfolio**, vá em **Segurança do Negócio** → **Verificação do Negócio** (ou **Configurações do Negócio** → **Central de Segurança**) → **Iniciar Verificação**.
2. Informe: razão social exata, CNPJ, endereço, telefone comercial, site.
3. Meta solicita documento comprobatório — para empresas brasileiras, normalmente aceita: Cartão CNPJ, Contrato Social ou documento societário equivalente. Envie em PDF/imagem legível.
4. Prazo típico informado pela Meta: **2 a 5 dias úteis**. Pode haver uma etapa adicional de confirmação por telefone/e-mail comercial — mantenha o telefone informado acessível.
5. Acompanhe o status em **Central de Segurança** → indicador deve mudar para **Verificado**.

> **Bloqueante:** as etapas 5–9 abaixo (registro de número, saída do modo desenvolvimento) dependem deste status. Inicie a verificação o quanto antes — é o item de maior latência de todo o processo.

## Etapa 3 — Aceite dos Termos da Plataforma WhatsApp Business

1. Em [developers.facebook.com/apps](https://developers.facebook.com/apps/) → app do cliente (criado na Etapa 1) → menu lateral **WhatsApp** → **Introdução** (ou **Primeiros Passos**).
2. Se o produto "WhatsApp" ainda não foi adicionado ao app, clique **Adicionar produto** → **WhatsApp** → **Configurar**.
3. Revise e aceite os **Termos de Serviço da Plataforma WhatsApp Business** e a **Política de Comércio** quando solicitado (bloqueia o fluxo até aceitar).

## Etapa 4 — Advanced Access: não se aplica neste modelo (nota importante)

Como cada app Meta criado (Etapa 1) pertence e opera **exclusivamente sobre o WABA da própria empresa dona do app** (o cliente, nunca um WABA de terceiro), este cenário corresponde ao fluxo padrão "Get Started" da Meta para negócio único — **não** ao fluxo de Solution Provider/Tech Provider. Pesquisa realizada em julho/2026 confirma: *Advanced Access* às permissões `whatsapp_business_messaging` e `whatsapp_business_management` só é exigido quando o app precisa acessar WABAs que não pertencem à própria empresa dona do app; para gerenciar o próprio WABA, o **acesso padrão (Standard Access) já é suficiente**, sem necessidade de solicitar Acesso Avançado nem passar pelo formulário de justificativa de Solution Provider.

Ainda assim, ao sair do modo desenvolvimento (Etapa 9), a própria interface do app pode apresentar uma etapa leve de revisão/checklist (distinta do App Review de Advanced Access) — as fontes consultadas não são unânimes sobre os exatos gatilhos dessa checagem básica, que pode variar por conta/região. **Recomendação:** ao chegar na Etapa 9 de cada cliente, verificar diretamente em `<app-do-cliente>` → **Revisão do Aplicativo** o que a própria Meta está pedindo naquele momento, em vez de assumir de antemão — e não solicitar Acesso Avançado a menos que a interface explicitamente exija.

## Etapa 5 — Criar/associar o WABA (WhatsApp Business Account) e o número de telefone do cliente

1. No app do cliente (Etapa 1) → **WhatsApp** → **Configuração da API** (ou **Erros de Comissionamento**/**Introdução**, dependendo do layout).
2. Em **De**, clique **Adicionar número de telefone** → preencha o número comercial do cliente (precisa ser um número não cadastrado em nenhum outro WhatsApp — recomenda-se um número novo, dedicado, comprado especificamente para o WhatsApp Business do cliente).
3. Verifique o número via SMS/chamada (código enviado pela Meta).
4. Nomeie o **Perfil de Exibição** (nome que aparecerá para os pacientes do cliente no WhatsApp) e a categoria do negócio (ex.: **Saúde**).
5. Anote os dois identificadores gerados nesta tela — serão digitados na Etapa 7, direto na tela do QiON:
   - **WABA ID** (`WhatsApp Business Account ID`) — aparece em **Configuração da API**, campo "ID da conta do WhatsApp Business".
   - **Phone Number ID** — aparece na mesma tela, associado ao número recém-cadastrado.
6. **Cliente com várias unidades:** repita os passos 2 a 4 na **mesma** conta para o número de cada unidade, cada um com o seu Perfil de Exibição. O WABA ID é o mesmo para todas; anote o Phone Number ID de cada número junto com o nome da unidade — número trocado entre unidades faz a unidade ignorar as próprias mensagens (Etapa 7, passo 5).

## Etapa 6 — Gerar o token de acesso permanente (System User)

Um token temporário (24h, gerado na tela "Configuração da API") **não deve** ser usado em produção. O correto é um **token permanente vinculado a um System User**.

1. No **Business Portfolio do cliente** (Etapa 1) → **Configurações do Negócio** → **Usuários** → **Usuários do Sistema** (*System Users*).
2. Crie um novo usuário do sistema com papel **Admin** (um por cliente — não reutilizar entre clientes, para manter o isolamento total de credenciais).
3. Em **Adicionar Ativos**, vincule o **app do cliente** e o **WABA do cliente** (criado na Etapa 5) a esse usuário do sistema, com permissão **Total Control**.
4. Clique **Gerar Novo Token** → selecione o app do cliente → marque as permissões `whatsapp_business_messaging` e `whatsapp_business_management` (acesso padrão, suficiente neste modelo — ver Etapa 4) → **Gerar Token**.
5. **Copie o token imediatamente** — a Meta exibe apenas uma vez. Este é o token permanente (não expira, salvo revogação manual) que será digitado na Etapa 7.
6. **Cliente com várias unidades:** um só usuário do sistema e um só token para o cliente, salvo em todas as unidades. Se o token vazar ou for revogado, todas as unidades param de enviar juntas: gere um novo e salve-o em cada unidade.

## Etapa 7 — Cadastrar as credenciais dentro do QiON

Feito pelo **administrador do cliente**, já logado na própria instância — não envolve a equipe QiON nem scripts.

1. Antes de começar, separe os dois valores do webhook:
   - **Verify Token** — você escolhe (qualquer gerador de senha serve). Não vem da Meta; é o mesmo valor que será colado na Etapa 8.
   - **Webhook Secret** — **não é inventado**: é a **Chave Secreta do Aplicativo** (*App Secret*) do app do cliente, em **Configurações do App** → **Básico** → **Chave Secreta do Aplicativo** → **Mostrar**. A Meta assina cada notificação com essa chave e o QiON confere a assinatura com o valor salvo aqui (`app/whatsapp/webhook_handler.py::verificar_assinatura`). Valor diferente ou campo vazio: o QiON recusa toda notificação (HTTP 401) e nada chega — nem mensagens, nem botões, nem status.
2. Na instância do cliente, abra **Configurações** → card **WhatsApp Business** → **Configurar credenciais** (`/identity/configuracoes/whatsapp`).
3. Preencha: **Phone Number ID** e **WABA ID** (Etapa 5), **Token de Acesso** (Etapa 6), **Verify Token** e **Webhook Secret** (separados no passo 1).
4. Salve. O QiON cifra o token e grava a configuração no próprio banco da instância (`usuario_whatsapp_config`), vinculada ao administrador — nenhuma credencial é enviada para fora da instância do cliente.
5. **Cliente com várias unidades:** repita os passos 2 a 4 em cada unidade. Mudam por unidade: **Phone Number ID** (o do número daquela unidade) e **Verify Token** (escolha um diferente para cada unidade). São iguais em todas: **WABA ID**, **Token de Acesso** e **Webhook Secret** (o app é um só, então a Chave Secreta do Aplicativo também). Cada unidade só processa as notificações do próprio Phone Number ID e ignora as dos outros números (`app/whatsapp/webhook_handler.py::_de_outro_numero`).

## Etapa 8 — Configurar o Webhook no painel da Meta (obrigatório em produção)

Sem o webhook, a instância só **envia**. Tudo o que vem da Meta para o QiON chega por ele (`POST /whatsapp/webhook`, `app/whatsapp/webhook_handler.py::handle_post_webhook`):

- **mensagens recebidas** dos pacientes — chat e mensagens recebidas (`_processar_mensagens`); sem elas, a janela de 24 horas nunca abre e a resposta fica bloqueada (`app/repositories/mensageria.py::existe_mensagem_recebida_na_janela`);
- **mídia recebida** (áudio, imagem, vídeo e documento) — o campo `messages` traz só o identificador do arquivo; o QiON baixa sozinho, em até alguns minutos, e mostra no chat (`app/whatsapp/midias.py`), porque a Meta só guarda a mídia por 7 dias;
- **botões** — confirmação de presença do lembrete e da confirmação de agendamento, que passa o agendamento a “confirmado” (`_processar_confirmacao_presenca`), e aceite de documento (`_processar_aceite_documento`);
- **status** das mensagens enviadas — entregue, lida e falha (`_processar_status`): ficam gravados na mensagem da fila (`app/repositories/mensageria.py::registrar_status_entrega`) e no log de auditoria.

Os passos 1 a 8 abaixo valem para o caso padrão: um app por instância. Cliente com várias unidades num app só (ver “Modelo adotado”): faça os passos 1 a 8 uma vez e depois a seção **Vários números no mesmo app**, no fim desta etapa.

1. A instância QiON do cliente já deve estar publicada em produção (`https://<dominio-cliente>/whatsapp/webhook` acessível — ver `docs/runbook_deploy_multicliente.md` ou `docs/runbook_deploy_multicliente_vultr.md`) e a Etapa 7 já deve ter sido concluída, com o Verify Token e o Webhook Secret (App Secret) salvos.
2. No app do cliente → **WhatsApp** → **Configuração** → **Webhook** → **Editar**.
3. **URL de Callback:** `https://<dominio-cliente>/whatsapp/webhook`.
4. **Verify Token:** cole exatamente o mesmo valor salvo na Etapa 7.
5. Clique **Verificar e Salvar** — a Meta faz o handshake `GET` (`hub.mode=subscribe`) contra a URL; se o QiON responder corretamente (`app/routers/whatsapp.py::get_webhook`), o campo fica verde/confirmado. Se falhar, confira se a Etapa 7 foi salva com sucesso e se o domínio está acessível publicamente antes de tentar de novo.
6. Em **Campos do Webhook**, assine (*Subscribe*) o campo **`messages`** — obrigatório. Pela documentação oficial da Meta, ele traz as mensagens recebidas, as respostas de botão e o status (entregue, lida, falha) das mensagens enviadas; não há campo separado de status a assinar.
7. **`message_template_status_update` é opcional:** o QiON não lê esse campo (`app/whatsapp/webhook_handler.py` só trata `messages` e `statuses`). Assinar não causa erro — a notificação é aceita e ignorada. O status dos templates (aprovado, rejeitado) chega ao QiON pela sincronização: automática uma vez por dia (`app/whatsapp/templates_sync.py::iniciar_loop_sincronizacao`) e pelo botão **Sincronizar** em `/whatsapp/` ou em `/mensageria/templates/`.
8. **Teste depois de salvar:** de um celular, mande uma mensagem ao número do cliente e confira que ela aparece no chat do QiON em poucos segundos. Se não aparecer, a causa mais comum é o Webhook Secret diferente da Chave Secreta do Aplicativo (Etapa 7): o QiON responde 401 e a Meta tenta reenviar por até 7 dias.

### Vários números no mesmo app (cliente com várias unidades)

O painel do app aceita **um só** endereço de webhook, e cada unidade é um servidor. Por isso o endereço é definido **por número**, pela API da Meta: ela procura primeiro o endereço do número, depois o da conta (WABA) e por último o do app. Não use o endereço por conta: ele valeria para todos os números ao mesmo tempo.

1. Faça os passos 1 a 8 acima uma vez, com a **unidade principal** (escolha uma): URL de Callback e Verify Token dela. O endereço do app recebe o que não tem endereço próprio e os avisos de modelos e da conta, que a Meta nunca manda ao endereço do número; o QiON não usa esses avisos (passo 7).
2. Confira que o app está inscrito na conta: a resposta de `GET /<WABA_ID>/subscribed_apps` lista o app do cliente. Se não listar, inscreva com `POST /<WABA_ID>/subscribed_apps`, sem corpo.
3. Para **cada número** (inclusive o da unidade principal), aponte o webhook para a sua unidade com `POST /<PHONE_NUMBER_ID>`, corpo `webhook_configuration` com `override_callback_uri` = `https://<dominio-da-unidade>/whatsapp/webhook` e `verify_token` = o Verify Token salvo **naquela** unidade (Etapa 7).
4. Confira cada número com `GET /<PHONE_NUMBER_ID>?fields=webhook_configuration`: o campo `phone_number` tem de ser o endereço da unidade dona do número, e `application`, o endereço do app (passo 1). O campo `whatsapp_business_account` só aparece se a conta tiver endereço próprio — neste modelo, não deve aparecer.
5. Teste cada unidade como no passo 8: a mensagem mandada ao número de uma unidade aparece no chat dela e em nenhuma outra.
6. Para desfazer o endereço de um número, repita o passo 3 com `override_callback_uri` vazio (`""`): o número volta a usar o endereço do app.

Comandos no PowerShell, com o token permanente da Etapa 6 (digitado sem aparecer na tela e sem ir para o histórico):

```powershell
$token = [System.Net.NetworkCredential]::new("", (Read-Host "Token permanente (Etapa 6)" -AsSecureString)).Password
$h = @{ Authorization = "Bearer $token" }
$api = "https://graph.facebook.com/v25.0"  # mesma versão de _GRAPH_API_VERSION em app/whatsapp/api_client.py

# Passo 2 — app inscrito na conta
Invoke-RestMethod -Headers $h -Uri "$api/<WABA_ID>/subscribed_apps" | ConvertTo-Json -Depth 5

# Passo 3 — endereço do número (repita para cada unidade)
$corpo = @{ webhook_configuration = @{
    override_callback_uri = "https://<dominio-da-unidade>/whatsapp/webhook"
    verify_token = "<Verify Token da unidade>"
} } | ConvertTo-Json
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" -Body $corpo -Uri "$api/<PHONE_NUMBER_ID>"

# Passo 4 — conferência
Invoke-RestMethod -Headers $h -Uri "$api/<PHONE_NUMBER_ID>?fields=webhook_configuration" | ConvertTo-Json -Depth 5
```

**O que fica compartilhado entre as unidades:**

- Chave Secreta do Aplicativo (Webhook Secret) e token permanente: os mesmos em todas (Etapas 6 e 7).
- **Modelos de mensagem:** a lista é da conta, então todas as unidades sincronizam os mesmos modelos. **Excluir um modelo em uma unidade apaga-o na Meta para todas** (`app/whatsapp/api_client.py::excluir_template`); nas outras unidades ele sai na próxima sincronização, se não estiver ligado a uma finalidade. Combine com o cliente quem cuida dos modelos.
- Saída do modo desenvolvimento (Etapa 9): uma vez só, no app.

## Etapa 9 — Sair do modo desenvolvimento (Live)

1. Com a Etapa 2 (verificação de negócio do cliente) concluída, vá no app do cliente → topo da página → alterne de **Em desenvolvimento** para **Ativo (Live)**. Como não se aplica Advanced Access neste modelo (Etapa 4), a verificação de negócio tende a ser o único bloqueante real para este passo — mas confirme na própria tela do app se algo mais está pendente antes de tentar.
2. Enquanto o app permanecer em desenvolvimento, o envio fica **restrito a números cadastrados manualmente como testadores** (até 5) — suficiente para validar o cliente-piloto, mas não para operação comercial.

## Etapa 10 — Nome de usuário do número (reservar na implantação)

Desde 29/06/2026 a Meta deixa reservar um **nome de usuário** para cada número da empresa (um nome por número; dois números não têm o mesmo nome). O nome não esconde o número da empresa. Ele fica **reservado** e só aparece para quem conversa com a empresa quando a Meta liberar o recurso no país. Reserve na implantação de cada cliente novo, com o número já registrado na API (Etapa 5).

1. **Escolha o nome com o cliente, uma vez só.** Regras da Meta: só letras sem acento (a-z), números (0-9), ponto e sublinhado; de 3 a 35 caracteres; pelo menos uma letra; sem ponto no início, no fim ou dois seguidos; não começa com `www.` nem termina como domínio (`.com`, `.org`, `.net`…). Maiúscula não faz diferença; ponto e sublinhado fazem (`clinica.x` e `clinica_x` são nomes diferentes). A Meta limita as trocas de nome de cada número (o texto da página copiado em 05/11/2026 dizia 2 trocas a cada 14 dias), por isso a escolha é feita com o cliente antes de reservar.
2. **Veja se a Meta já sugere um nome:** na tela do número (WhatsApp Manager → **Números de telefone** → o número → **Nome de usuário**) ou por `GET /<PHONE_NUMBER_ID>/username_suggestions`. Nome sugerido pela Meta tem mais chance de aprovação.
3. **Confira os requisitos antes de reservar:** número registrado na API de Nuvem (senão, erro 133010); portfólio com limite de mensagens maior (portfólio novo pode ainda não ter: erro 147002); se o nome é o mesmo de uma Página do Facebook ou de um Instagram do cliente, ligue antes o número a essa Página ou Instagram, com controle total ou acesso parcial com a permissão `manage_phone` (senão, erros 147003 e 147004). Número que está só no app WhatsApp Business reserva o nome pelo próprio app.
4. **Reserve:** WhatsApp Manager (ou Meta Business Suite) → o número → **Nome de usuário** → informe o nome e confirme; pela API, `POST /<PHONE_NUMBER_ID>/username` com o campo `username`. Para passar um nome de um número para outro do mesmo portfólio, a API aceita `transfer_action: force_transfer`.
5. **Confira:** `GET /<PHONE_NUMBER_ID>/username` mostra o nome e o status — `reserved` (reservado, ainda não aparece) ou `approved` (aparece no WhatsApp). Guarde a captura da tela com o status.

**No QiON não há nada a configurar.** O campo de webhook `business_username_updates` (aviso de mudança de status do nome) é opcional: o QiON não o lê, então não precisa ser assinado. Mensagens de quem usa nome de usuário e chega sem o número já são tratadas: o QiON guarda o identificador da pessoa e separa as conversas. Responder só pelo identificador, sem o número, ainda não é feito.

---

## Checklist rápido por cliente novo

- [ ] Etapa 1: Business Portfolio + app Meta próprios do cliente criados
- [ ] Etapa 2: verificação de empresa do cliente concluída (**Verificado**)
- [ ] Etapa 3: termos da Plataforma WhatsApp Business aceitos
- [ ] Etapa 5: WABA + número do cliente criados e verificados → anotar `WABA_ID` e `PHONE_NUMBER_ID`
- [ ] Etapa 6: token permanente gerado via System User próprio do cliente → copiar (só aparece uma vez)
- [ ] Etapa 7: credenciais cadastradas em `/identity/configuracoes/whatsapp` pelo próprio administrador do cliente (Webhook Secret = Chave Secreta do Aplicativo)
- [ ] Etapa 8: Webhook configurado e verificado (handshake OK), campo `messages` assinado e mensagem de teste recebida no chat do QiON
- [ ] Cliente com várias unidades: número de cada unidade na mesma conta, credenciais salvas em cada unidade (Phone Number ID e Verify Token próprios) e webhook de cada número apontado para a sua unidade, conferido pelo `GET` (Etapa 8, “Vários números no mesmo app”)
- [ ] Etapa 9: app do cliente em modo **Ativo (Live)**
- [ ] Etapa 10: nome de usuário escolhido com o cliente e reservado em cada número; status `reserved` ou `approved` conferido pelo `GET /<PHONE_NUMBER_ID>/username`
- [ ] Confirmar template(s) aprovado(s) no painel (`Gerenciador do WhatsApp` → `Templates de Mensagem`) antes de liberar o envio real ao cliente

## Nota — Embedded Signup não se aplica a este modelo

A Meta anunciou a descontinuação do **Embedded Signup v2 em 15/10/2026** (migração obrigatória para v4). Esse recurso é específico de Tech Providers (um app central onboardando WABAs de terceiros) — **não se aplica** ao modelo de independência total confirmado para o QiON, onde cada cliente tem seu próprio app. A data é mencionada aqui apenas como registro; nenhuma ação é necessária.
