# Parecer Técnico — Implantação WhatsApp Business (Meta Cloud API) Multi-Cliente

**Data:** 2026-07-10
**Autor:** Assistente técnico (a pedido de Augusto)
**Escopo:** (1) validação de `app/whatsapp/` contra os padrões canônicos do QiON; (2) parecer sobre a proposta de automação da ponta QiON (injeção de credenciais no banco + validação de webhook) para o modelo de implantação VPS multi-cliente (`docs/runbook_deploy_multicliente.md`).

**Atualização (2026-07-10, mesmo dia):** após avaliar a Parte 2 original deste parecer, Augusto decidiu que a automação é desnecessária — cada cliente gera as próprias credenciais na Meta e efetua o cadastro manual no QiON pela tela já existente `/identity/configuracoes/whatsapp`. A Parte 2 abaixo foi reescrita para refletir essa decisão; o raciocínio da proposta original de automação foi removido por não ser mais aplicável, não por estar tecnicamente incorreto.

**Atualização (2026-10-22, item 4.1 / W11 do painel “Integração WhatsApp Business”):** o túnel de webhook (`tunnel`, `tunnel_health`) foi removido em `eab98a9` (item 19.22) — o webhook só funciona na instância publicada, pela URL pública (`docs/manual_implantacao_whatsapp_meta.md`, Etapa 8), e o Webhook Secret é a Chave Secreta do Aplicativo (*App Secret*) da Meta (mesmo manual, Etapa 7). O Achado 1.4 foi resolvido: a chave Fernet é gerada por cliente no provisionamento (`deploy/provisionar_cliente.py`, `deploy/provisionar_cliente_vultr.py`) e gravada pelo `deploy/cloud-init-cliente.yaml.tmpl`. O Achado 1.7 foi superado: a Graph API está em `v25.0` (`app/whatsapp/api_client.py`). Os números de linha citados abaixo são do código de 2026-07-10.

**Atualização (2026-12-07, item 19.114 do painel “Backlog QiON — Sequenciamento”):** o *fallback* em texto puro citado na seção 1.3 deixou de existir. Quando a cifragem falha, `app/whatsapp/webhook_handler.py` grava o marcador `(não gravado: falha ao cifrar)` em `wapp_mensagens_recebidas.payload_raw` e registra no log só o tipo do erro; os campos já extraídos da mensagem (número, tipo, texto e identificação da mídia) continuam gravados.

---

## Parte 1 — Validação de `app/whatsapp/`

Cruzamento do código real (lido nesta sessão) com `docs/padroes_canonicos.md`, o padrão **Router → Service → Repository** e a Infraestrutura de Conformidade Canônica descrita em `qion-overview`.

### 1.1 Estrutura e inventário

`app/whatsapp/` contém 13 módulos (`api_client`, `audit_log`, `dispatcher`, `exceptions`, `finalidades`, `lgpd`, `optin_manager`, `phone_validator`, `rate_limiter`, `retry_policy`, `scheduler`, `templates_sync`, `webhook_handler`) — lista atualizada em 2026-10-22: `tunnel` e `tunnel_health` saíram em `eab98a9` (item 19.22) e `finalidades` entrou depois deste parecer. Config em banco (v1.25.0) implementada em `app/services/whatsapp_config.py` + `app/repositories/whatsapp_config.py`, sobre a tabela `usuario_whatsapp_config` (migration 051) — **confirmado**.

### 1.2 Aderência arquitetural (Router → Service → Repository)

- `app/routers/whatsapp.py` delega corretamente a serviços (`svc_wapp_config`, `svc_mensageria`) e módulos de domínio (`webhook_handler`, `optin_manager`, `templates_sync`) — sem SQL direto no router. **Conforme.**
- Os workers de background (`dispatcher.iniciar_dispatcher`, `templates_sync.iniciar_loop_sincronizacao`, `lgpd.iniciar_purge_loop`) acessam `svc_wapp_config`/repositórios diretamente, sem passar por um router — **correto para tasks `asyncio` de startup**, já que não há requisição HTTP a rotear; é o mesmo padrão dos demais loops do sistema.
- `app/repositories/whatsapp_config.py`: SQL puro via `sqlite3`, sem ORM — **conforme**. `upsert()` não usa transação própria; a transação (`BEGIN IMMEDIATE`/`commit`/`rollback`) é responsabilidade do chamador (`services/whatsapp_config.py:65-71`) — padrão correto e consistente com o resto do projeto.
- Regra BR* (LIKE sem `normalize()`): não há cláusulas `LIKE` em `app/repositories/whatsapp_config.py` nem em `app/repositories/mensageria.py` sobre colunas de texto livre relacionadas a este módulo — **não aplicável, sem violação**.

### 1.3 Segurança e LGPD

- Token cifrado em repouso via Fernet (`app/whatsapp/lgpd.py:42-47`, chamado por `services/whatsapp_config.py:7-17`) — **conforme a decisão registrada na migration 051**.
- Verificação de assinatura do webhook (`webhook_handler.py:11-21`) e do `hub.verify_token` no handshake GET (`webhook_handler.py:24-29`) usam `hmac.compare_digest` — resistente a timing attack, como descrito em `qion-overview` ("Robustez v1.21"). **Conforme.**
- Payload do webhook é cifrado antes de persistir (`webhook_handler.py:46-50`), com *fallback* em texto puro só em caso de falha de cifragem (logado em `stderr`) — aceitável, mas é um ponto de atenção operacional (ver 2.7).
- Purge LGPD de `wapp_mensagens_recebidas` após 90 dias (`lgpd.py:50-64`) — implementado e ativo.

### 1.4 Achado 1 — `QUION_WAPP_FERNET_KEY` não é gerada no provisionamento (bloqueia automação)

`app/whatsapp/lgpd.py:12-21` (`get_fernet()`): se `QUION_WAPP_FERNET_KEY` estiver vazia, a função **gera uma chave nova, grava no `.env` e levanta `RuntimeError` exigindo reinício do servidor** antes de aceitar qualquer cifragem.

`deploy/cloud-init-cliente.yaml.tmpl:37` grava `QUION_WAPP_FERNET_KEY=` **vazia** para todo cliente novo (mesmo padrão do bloco legado `QUION_WAPP_*`, comentado como "deliberadamente vazio" nas linhas 29-31 — mas esse comentário vale para as credenciais Meta, não para a chave Fernet, que é infraestrutura local e nunca deveria ficar vazia).

**Consequência prática:** a primeira chamada a `svc_wapp_config.salvar()` em uma instância nova — feita pelo próprio administrador do cliente, ao preencher `/identity/configuracoes/whatsapp` pela primeira vez — vai falhar, reescrever o `.env` sozinha e exigir `systemctl restart qion` manual antes de qualquer nova tentativa. Esse comportamento afeta o cadastro manual tanto quanto afetaria uma automação; é o único item deste parecer que segue como ação de engenharia recomendada (ver Parte 2, 2.2).

**Correção recomendada:** gerar `QUION_WAPP_FERNET_KEY` (uma `Fernet.generate_key()` por cliente, nunca reaproveitada entre clientes) no próprio `deploy/provisionar_cliente.py`, no mesmo ponto em que `admin_secret` já é gerado (`provisionar_cliente.py:203`), e substituir um novo placeholder `__WAPP_FERNET_KEY__` no template — mesmo padrão de `__ADMIN_SECRET__`.

### 1.5 Achado 2 — dependência de ordem: administrador precisa existir antes da credencial WhatsApp

`usuario_whatsapp_config.usuario_id` tem FK `NOT NULL` para `usuarios(id)` (migration 051) e `repositories/whatsapp_config.buscar_administrador_ativa()` faz `JOIN` com `usuarios WHERE papel = 'administrador'`. Não há administrador até que o cliente (ou a equipe QiON) complete `/identity/setup` — que, pelo checklist de `docs/runbook_deploy_multicliente.md` (Fase 4), **acontece depois** da Droplet estar no ar, como passo separado e manual do cliente.

**Consequência:** o script de injeção de credenciais (Solicitação 2) **não pode** ser executado como parte síncrona de `deploy/provisionar_cliente.py` — nesse momento o `usuarios` da instância do cliente ainda está vazio. Precisa ser um passo **posterior e independente**, disparado quando (a) o cliente já tiver seu primeiro administrador cadastrado **e** (b) as credenciais Meta já tiverem sido obtidas.

### 1.6 Achado 3 — `provisionar_cliente.py` não tem acesso de rede/processo ao banco do cliente

`deploy/provisionar_cliente.py` roda na máquina do operador (usa `doctl` e a API HTTP da Cloudflare) — não importa `app.*`, não abre SSH, não tem acesso ao SQLite da Droplet do cliente (isolado por design: "isolamento total de processo e de disco", `docs/runbook_deploy_multicliente.md:13`; nginx só expõe `127.0.0.1:8000` via proxy — sem porta de banco exposta). "Acoplar" o script de credenciais **dentro do mesmo processo Python** de `provisionar_cliente.py`, como sugerido na Solicitação 2, não é arquiteturalmente viável sem antes abrir um canal (SSH) para a Droplet — ver recomendação em 2.3.

### 1.7 Achado 4 — versão da Graph API desatualizada

`app/whatsapp/api_client.py:12`: `_BASE_URL = "https://graph.facebook.com/v19.0"`. Pesquisa realizada nesta sessão (julho/2026) indica a versão estável atual da Graph API como **v21.0**; a Meta costuma manter cada versão da Graph API viva por cerca de 2 anos a partir do lançamento — v19.0 foi lançada em janeiro/2024, portanto está próxima ou já dentro da janela de descontinuação. **Recomendação:** atualizar `_BASE_URL` antes de escalar para clientes em produção (fora do escopo deste parecer — sugerido como item de manutenção separado, não incluído no prompt de automação abaixo para não misturar responsabilidades).

### 1.8 Conclusão da Parte 1

`app/whatsapp/` está **estruturalmente conforme** aos padrões canônicos (Router → Service → Repository, SQL puro, `BEGIN IMMEDIATE`, cifragem Fernet, HMAC constant-time). Não há violações de UI/JS/HTML/backend (regras BR*) neste subpacote. Os quatro achados acima (1.4–1.7) não são desvios de padrão, mas **lacunas operacionais** que precisam ser resolvidas *antes* de a automação pedida na Solicitação 2 funcionar de ponta a ponta — tratadas na Parte 2.

---

## Parte 2 — Decisão: cadastro manual, sem automação

### 2.1 Decisão confirmada

Augusto avaliou a proposta original de automação (script `scripts/configurar_whatsapp_cliente.py` + wrapper SSH + script de validação de webhook) e decidiu **não implementá-la**: cada cliente gera as próprias credenciais na Meta (`docs/manual_implantacao_whatsapp_meta.md`) e efetua o cadastro manualmente dentro do próprio QiON, pela tela já existente `/identity/configuracoes/whatsapp` — que já chama exatamente `app.services.whatsapp_config.salvar()`, a mesma função que a automação proposta iria chamar.

**Concordância técnica com a decisão:** a automação era redundante com uma superfície de entrada que o produto já tem, construída e testada, para exatamente essa operação. O caminho por SSH, além de não agregar nada que a UI não faça, introduzia superfície de risco real e desnecessária — o token de acesso precisaria trafegar como argumento de linha de comando remoto (exigindo escaping cuidadoso para não virar injeção de shell, além de ficar exposto em histórico/processo do host remoto), e a QiON precisaria manter acesso SSH de operador para a Droplet de cada cliente. O cadastro via UI, feito pelo próprio administrador do cliente com HTTPS + campo `password`, é o mesmo modelo de confiança já usado para o login administrativo do sistema — mais simples e não menos seguro.

### 2.2 O que continua válido independente desta decisão

O **Achado 1.4** (Parte 1) não é uma peça de automação — é um bug de correção que afeta igualmente o cadastro manual: `deploy/cloud-init-cliente.yaml.tmpl:37` grava `QUION_WAPP_FERNET_KEY=` vazio para todo cliente novo, e `app/whatsapp/lgpd.py:12-21` auto-gera uma chave nova e aborta com `RuntimeError` na primeira cifragem se a chave estiver ausente. Isso significa que o **primeiro** administrador de **qualquer** cliente novo que preencher `/identity/configuracoes/whatsapp` vai receber um erro na primeira tentativa de salvar, sem entender por quê, até alguém reiniciar o serviço manualmente na Droplet. Essa correção é recomendada independentemente da automação ter sido descartada — é tratada como o único item de execução deste parecer, no prompt `docs/archive/prompt_whatsapp_automacao_multicliente.md` (agora reduzido a esse único lote).

### 2.3 Itens descartados nesta revisão

- Script `scripts/configurar_whatsapp_cliente.py` (injeção de credenciais via SSH) — descartado, substituído pelo cadastro manual já existente na UI.
- Script `scripts/validar_webhook_whatsapp.py` (teste de handshake do webhook) — descartado junto, por ser parte do mesmo pacote de automação que deixou de fazer sentido; se no futuro a operação sentir falta de um diagnóstico rápido de webhook (ex.: suporte a clientes com dúvida sobre configuração), pode ser retomado como ferramenta isolada — não é um débito técnico, é uma conveniência opcional.
- Atualização de `docs/runbook_deploy_multicliente.md` com um "novo passo automatizado" — não se aplica mais; o runbook de infraestrutura permanece como já estava (WhatsApp é responsabilidade do cliente, dentro do próprio sistema), sem alteração necessária.
