# QiON — Gestão Clínica

**Versão:** 1.85.1 (2026-12-23)
**Autor:** Augusto César Almeida Modesto
**Titular dos direitos:** C S VALERIO & CIA
**Licença:** código AGPL-3.0-or-later · documentação CC BY-SA 4.0 · marca QiON não licenciada — ver `LICENSE`, `NOTICE` e `REUSE.toml`

---

## Visão Geral

**QiON** é um sistema de gestão clínica para profissionais de saúde autônomos e pequenas clínicas, **multiusuário** por instância (papéis administrador/profissional/colaborador, desde a v1.25.0). Cobre o ciclo completo de atendimento: agendamento por profissional, prontuário eletrônico (rotulado na UI como "Ficha de Evolução"), documentos clínicos com PDF e assinatura digital ICP-Brasil (incl. verificação pública no padrão VALIDAR do ITI), perfil clínico com galeria de imagens/anexos, fluxo de caixa e comissões (Financeiro), impressão de Procedimentos Operacionais Padrão (POPs), trilha de auditoria, comunicação via WhatsApp Business API, importação em lote (CSV) e implantação/migração de dados de sistemas legados.

Sem Docker. Sem arquitetura multi-tenant em banco compartilhado — cada instância tem seu próprio SQLite. Deploy manual via `rsync`/`ssh` (procedimento canônico e caminho de fallback) ou assistido por workflows do GitHub Actions, acionados manualmente (`gh workflow run`) — não há deploy automático por push. A CI é a de conformidade (`.github/workflows/conformidade.yml`, `scripts/check_conformance.py` em PR e push em `main` e nas linhas `release/**`); a suíte de testes (`pytest`) não roda em CI.

**Modos de operação:**

| Modo | Descrição |
|---|---|
| **VPS (cliente único)** | Roda em servidor Linux (Ubuntu 22.04) com nginx + systemd. Acesso via HTTPS com domínio próprio. Runbook em `docs/runbook_deploy_producao_beta.md`. |
| **VPS (multi-cliente)** | Cada cliente tem conta própria no provedor (Vultr ou DigitalOcean) e recebe uma instância dedicada (VPS + SQLite próprios, isolamento total), criada de um Ubuntu 22.04 limpo com a base instalada pelo `cloud-init` (`deploy/preparar-base-cliente.sh`); snapshot da conta é opcional. Provisionadores: `deploy/provisionar_cliente_vultr.py` e `deploy/provisionar_cliente.py` (DigitalOcean). Roteamento por domínio próprio via Cloudflare for SaaS (Custom Hostnames). Runbooks em `docs/runbook_deploy_multicliente_vultr.md` e `docs/runbook_deploy_multicliente.md`. |

O modo desktop (instalador Windows `.exe`) foi descontinuado em 24/09/2026. A execução local em `http://127.0.0.1:8000` existe só como ambiente de desenvolvimento.

---

## Stack Tecnológica

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.12+ · FastAPI ≥ 0.137.2 · Uvicorn |
| Banco | SQLite 3 — WAL mode, `PRAGMA foreign_keys=ON`, `BEGIN IMMEDIATE` para escrita, sem ORM (`sqlite3` stdlib puro), migrations SQL versionadas em `app/migrations/` |
| Frontend | HTMX 1.9.12 · Jinja2 · CSS vanilla (17 arquivos em `app/static/css/`) · FullCalendar 6.1.11 · Quill 2.0.3 (com Quill Resize Module 2.2.2 e Quill Table Better 1.2.3) · Font Awesome Free 6.7.2 — bibliotecas de terceiros servidas de `app/static/vendor/`, sem CDN (licenças em `THIRD_PARTY_NOTICES.md`) |
| PDF | WeasyPrint ≥ 70 |
| Assinatura digital | pyHanko ≥ 0.32 · pyhanko-certvalidator ≥ 0.29 · cryptography ≥ 43.0.3 |
| WhatsApp | Meta Cloud API (Graph API v25.0) via httpx |
| Imagens | Pillow · pillow-heif (HEIC/HEIF) |
| Testes / Qualidade | pytest ≥ 9.0 · pytest-asyncio (`asyncio_mode = auto`) · pytest-cov · ruff (lint) |

---

## Arquitetura

Padrão **Router → Service → Repository**:

```
app/
├── routers/        # FastAPI — apenas HTTP (request/response)   [24 routers]
├── services/       # Lógica de negócio — sem dependência HTTP
├── repositories/   # Acesso ao banco — SQL puro via sqlite3
├── schemas/        # Pydantic schemas por domínio (subdiretórios)
├── migrations/     # Arquivos SQL versionados
├── templates/      # Jinja2 HTML + partials HTMX
├── static/         # css/, js/, vendor/ (fontawesome, fullcalendar, htmx, quill, quill-resize-module, quill-table-better), manifest PWA
├── whatsapp/       # Integração Meta WhatsApp Business API
└── sync/           # paths_frozen.py — resolução canônica de caminhos de dados
deploy/               # nginx.conf, qion.service, setup-vps.sh, backup.sh, provisionamento multi-cliente
docs/                 # Especificações, padrões canônicos, deploy, manuais, pareceres, prompts executáveis
scripts/              # Verificadores de conformidade, utilitários ICP-Brasil, implantação
tests/                # pytest — routers, services, repositories, integration, scripts, deploy, whatsapp
```

Os módulos auxiliares `app/routers/_importacao.py`, `_lista_retorno.py` e `_modelos.py` (prefixo `_`) são utilitários compartilhados entre routers — não expõem rotas próprias.

**Arquivos críticos — não modificar sem instrução explícita:** `app/database.py`, `app/sync/paths_frozen.py`, `app/whatsapp/dispatcher.py`.

### Routers

| Router | Prefixo | Responsabilidade |
|---|---|---|
| `api` | `/api` | Endpoints JSON para cache offline PWA (agenda, pacientes) |
| `editor_imagens` | `/api/editor` | Upload e entrega de imagens inseridas nos editores de texto rico (Quill) |
| `dashboard` | `/dashboard` | Página inicial com resumo de agendamentos e indicadores |
| `agendamentos` | `/agendamentos` | Rotas de suporte a agendamentos (autocomplete, filtros) |
| `identity` | `/identity` | Autenticação, perfil, horários, certificados ICP, configurações |
| `identity_usuarios` | `/identity/usuarios` | CRUD de usuários, convites, detalhe do usuário, trilha de auditoria, transferência de administrador, troca de papel, importação de profissionais por CSV |
| `pessoas` | `/pessoas` | CRUD de pessoas físicas, incl. "Tornar usuário", mesclagem de cadastros e lista de possíveis duplicidades (administrador) |
| `pessoas_juridicas` | `/pessoas-juridicas` | CRUD de pessoas jurídicas (múltiplas por usuário; PJ ativa selecionável) — restrito a `administrador` |
| `pacientes` | `/pacientes` | CRUD de pacientes, responsáveis legais e anexos diretos |
| `servicos` | `/servicos` | Catálogo de serviços clínicos — restrito a `administrador`/`colaborador` |
| `atendimento` | `/atendimento` | Ciclo completo de agendamento e atendimento, incl. seleção de agenda por profissional |
| `prontuarios` | `/prontuarios` | Prontuários eletrônicos ("Ficha de Evolução" na UI) com assinatura SHA-256 |
| `documentos` | `/documentos` | Documentos clínicos, PDF, assinatura ICP-Brasil, verificação pública (VALIDAR/ITI) |
| `pops` | `/pops` | Procedimentos Operacionais Padrão: categorias, modelos, impressão e Caderno |
| `profissional` | `/profissional` | Dados profissionais, especialidade, percentual de comissão, imagem de rubrica |
| `financeiro` | `/financeiro` | Fluxo de caixa, categorias, operadoras, comissões automáticas |
| `calendario` | `/calendario` | Feriados e bloqueios (PONTUAL / FIXO / MÓVEL) — restrito a `administrador`/`colaborador` |
| `mensageria` | `/mensageria` | Fila de mensagens WhatsApp, templates HSM e interface de chat — restrito a `administrador`/`colaborador` |
| `whatsapp` | `/whatsapp` | Configuração (em banco) e webhooks Meta WhatsApp Business API |
| `sobre` | `/sobre` | Página pública com versão, suporte, avisos da licença e endereço do código-fonte |
| `implantacao` | `/implantacao` | Autoatendimento web de migração legada (upload em partes, mapeamento de usuários, diagnóstico, execução e painel) — desligado por padrão |
| `pagamentos_webhook` | `/pagamentos` | Redirecionamento do link de pagamento (`/r/{token}`) e webhook de confirmação do Asaas (um endereço por credencial) — sem prefixo próprio |
| `pagamentos_cadastro` | `/identity/pagamentos` | Empresas de pagamento e credenciais do Asaas por titular (PF e PJ) — restrito a `administrador`, só com a cobrança habilitada |
| `relatorio_csp` | — | Recebe os avisos da política de segurança das telas (CSP, valendo desde o item 24.120) e os grava no journal — sem prefixo próprio |

---

## Módulos Funcionais

**Identidade / Multiusuário (v1.25.0+).** Papéis `administrador`, `profissional`, `colaborador`. Profissional vê apenas seus próprios registros; item "Pessoas" e aba "Mensagens" do Dashboard ficam ocultos para esse papel. Administrador convida usuários (`/identity/usuarios/convites`), ativa/desativa acessos, transfere papel de admin e gera nova senha (com troca forçada imediata). **Trilha de auditoria (v1.30.0):** registro append-only e imutável das ações administrativas e clínicas em todos os módulos, com filtros por usuário/entidade/ação/origem/período em `/identity/usuarios/auditoria` (restrito a administrador). Config de ambiente (Desenvolvimento/Produção) e versão exibidas em `/identity/configuracoes`. **Redefinição de senha (v1.53.0).** Código de verificação de 6 dígitos enviado por WhatsApp, com fallback por e-mail (Brevo); a senha só muda após a confirmação do código. **Tela do código (v1.65.0):** quem já recebeu um código — inclusive o enviado pelo administrador em "Tornar usuário" ou "Enviar código de verificação" — informa e-mail, código e senha nova em `/identity/recuperar-senha/codigo` (link "Já tenho um código" na tela de login). **Teste do e-mail:** em `/identity/configuracoes/email` o administrador envia um e-mail de teste e vê na tela o motivo de uma recusa da Brevo; a tela avisa quando a chave salva não pode ser lida neste servidor, e a falha de entrega do código fica no log do serviço (canal, código HTTP e mensagem da Brevo, sem a chave). **Telas sem sessão (v1.85.0):** 5 senhas erradas seguidas fecham o e-mail para aquele endereço por 15 minutos; no máximo 3 códigos de senha por usuário por hora; o nginx limita o login e a recuperação de senha por endereço. Trocar o e-mail de login ou o telefone no perfil pede a senha atual. Spec: `docs/especificacao_identity_multiusuario.md`.

**Agenda / Atendimento (v1.26.0+).** Administradores/colaboradores com 2+ profissionais escolhem a agenda em `/atendimento/selecionar-profissional`; com 1 profissional, seleção é automática. Campo "Profissional responsável" (busca, não dropdown) em agendamentos, documentos e mensagens; listagens filtráveis pelo mesmo campo. **Adaptação mobile (v1.33.0):** breakpoint único de 768px; a agenda abre por padrão na visão do dia com navegação entre dias; menu lateral vira painel deslizante. **Agenda por toque e tela do agendamento no celular (v1.66.0):** tocar num horário vazio abre o novo agendamento; serviços e anexos viram cartões e o botão "Tirar foto" anexa pela câmera. Specs: `docs/especificacao_agendamento_multiusuario.md`.

**Documentos.** Tabela `documentos` com assinatura SHA-256 interna; artefatos em `documentos_arquivos` (`impressao`/`assinado_icp`). PDF via WeasyPrint. Status: `rascunho → finalizado → assinado (ICP) → cancelado`. Filtro contextual por pessoa (v1.22.0+). **Verificação pública de autenticidade (v1.45.0):** `/documentos/{id}/verificar` aceita acesso sem sessão mediante hash de assinatura válido. **Validação oficial VALIDAR/ITI (v1.46.0+):** implementa o protocolo do ITI (Colar URL, Ler QR Code e resposta JSON `application/validador-iti+json`) para conferência de assinaturas por terceiros. **Aceite via WhatsApp (v1.37.0):** clique em "Concordar" em mensagens com finalidade `envio_documento_com_aceite` é registrado como aceite imutável e auditável.

**Perfil Clínico (v1.21.0+).** Linha do tempo por atendimento com galeria fullscreen (`QiON.GaleriaViewer`): zoom/pan, rotação, brilho/contraste, comparação lado a lado. Tipos de anexo homologados (v1.23.0, validados por magic bytes): PDF, JPEG, PNG, WebP, GIF, DOCX, XLSX, TXT, DOC, ODT, RTF, CSV, XLS, ODS, BMP, TIFF/TIF, HEIC/HEIF, DICOM, ZIP; desde a v1.67.0 também STL, RAR e MP4 (até 100 MB cada). Imagens e PDF abrem num visualizador na tela do agendamento, no Perfil Clínico e nos anexos do cadastro do paciente; a Galeria inclui os PDF.

**Financeiro (v1.31.0).** Fluxo de caixa simplificado: painel com a receber/a pagar/saldo previsto/margem, lançamentos manuais (receita/despesa) com baixa, estorno e cancelamento — nunca exclusão física. Categorias financeiras e operadoras de saúde como listas gerenciáveis; agendamento sem operadora é particular, com operadora os valores de serviço ficam somente leitura. **Comissões automáticas:** na baixa de receita vinculada a agendamentos, gera despesa pendente por profissional (rateio proporcional ao valor dos serviços) com painel de pagamento em lote. Toda mutação registrada na trilha de auditoria. **Cobrança por link de pagamento.** Cobrança emitida pelo Asaas na conta do emissor (pessoa física ou pessoa jurídica), enviada por WhatsApp e por e-mail, com baixa automática pelo aviso do Asaas; empresas e credenciais em `/identity/pagamentos/credenciais/`. Nasce desligada: liga-se por servidor com `QUION_COBRANCA_HABILITADA=true`. Specs: `docs/especificacao_financeiro.md` e `docs/especificacao_integracao_pagamentos_whatsapp.md`.

**Impressão de POPs (v1.35.0).** Procedimentos Operacionais Padrão (exigência ANVISA/Conselhos de Classe): categorias e modelos com editor de texto rico (Quill), cabeçalho PJ/PF automático, PDF gerado sob demanda. Caderno impresso com índice paginado (números de página reais via WeasyPrint). RBAC: `administrador` acesso total; `colaborador` apenas impressão e visualização; `profissional` sem acesso ao módulo. Importação CSV de categorias e modelos (v1.36.0). Spec: `docs/especificacao_impressao_pops.md`.

**Pessoas Jurídicas (v1.18.0+).** Múltiplas PJs por usuário (migration 045), PJ ativa selecionável, campo `codigo` (migration 047).

**Importação CSV (v1.24.0+).** Motor genérico (analisar → confirmar) para Serviços, Calendário, Modelos de Prontuário, Modelos de Documento, Categorias Financeiras e Categorias/Modelos de POPs, coordenado por `services/importacao_lote.py`. Spec: `docs/especificacao_rotinas_importacao.md`.

**Implantação / Migração Legada (v1.24.0+).** `scripts/implantacao.py` (`--dry-run`/`--executar`, com backup e rollback) migra dados históricos via subpacote `services/implantacao/`. **Autoatendimento web (v1.53.0):** fluxo em `/implantacao`, ligado e desligado pelo administrador no card "Importação de dados" de `/identity/configuracoes`. Manual oficial: `docs/manual_implantacao.md`.

**WhatsApp Business (Meta Cloud API).** Subpacote `app/whatsapp/` (dispatcher assíncrono, rate limiter, webhook handler, opt-in manager LGPD, sincronização de templates HSM, finalidades de mensagem). Interface de chat estilo WhatsApp Web (`/mensageria/chat`) e painel flutuante acessível de qualquer tela. Áudio, vídeo, imagem e documento recebidos abrem no chat; o QiON baixa o arquivo da Meta e o guarda por 90 dias (v1.73.0, migration 082). Config cifrada com Fernet, persistida no banco e exclusiva do administrador (v1.25.0, migration 051); instâncias antigas migram com `scripts/migrar_whatsapp_env_para_db.py`. Conversa com quem escreve só com nome de usuário (BSUID): o chat responde, pede o número pelo botão da Meta e mostra o número compartilhado (v1.83.0, migration 097).

**Terminologia de UI:** "Prontuário" aparece como **"Ficha de Evolução / Evolução do Tratamento"** desde a v1.20.0 (backend mantém os nomes originais, `prontuarios`).

**UX transversal (listas e formulários).** Todas as listas gerenciáveis do sistema oferecem: itens por página configurável (5/10/20/40/80/160/320 — v1.48.0), campos de busca por digitação com botão "Limpar" embutido, e preservação de contexto de retorno (página, filtro, item destacado) entre navegações. Mutações em Financeiro, POPs, Atendimento, Pacientes, Pessoas Jurídicas e WhatsApp exibem mensagens de status (toasts) padronizadas de sucesso/alerta/erro (v1.52.0).

---

## Banco de Dados

**Localização:** determinada por `QUION_DATA_DIR`. Sem esta variável, o fallback é `<raiz_projeto>/data/qion.db`; a pasta é criada automaticamente no startup (v1.24.4+). OneDrive **não é suportado** como local de dados (removido na v1.15.0, coluna `onedrive_conta` eliminada na migration 043).

```python
# app/sync/paths_frozen.py — função canônica de resolução de caminho
def pasta_quion() -> Path:
    data_dir = os.getenv("QUION_DATA_DIR")
    if data_dir:
        return Path(data_dir)
    return raiz_projeto() / "data"
```

**Regras de acesso (invioláveis):**
- `PRAGMA foreign_keys = ON` em toda conexão
- `PRAGMA journal_mode = WAL` ativado no bootstrap
- Transações de escrita com `BEGIN IMMEDIATE` (proteção TOCTOU)
- SQL direto via `sqlite3` stdlib — **nunca ORM**
- Função customizada `normalize(s)` registrada em toda conexão (normalização Unicode acento-insensível para buscas)
- Violação de FK durante `run_migrations()` interrompe a inicialização (v1.21.0+)

### Migrations (001–098)

Principais marcos por área (lista completa em `app/migrations/`):

| Migration | Tabelas / Alterações |
|---|---|
| `001`–`008` | Núcleo do domínio monousuário original: identidade, pessoas/pacientes, serviços, atendimento, prontuários, documentos, calendário, mensageria |
| `009`–`013` | Integração WhatsApp: fila, templates, opt-in, log de auditoria, campos de rastreio (`wamid`) |
| `014`–`032` | Extensões e correções incrementais: papéis/bloqueio de conta, tipos de calendário, tipos de agendamento, pessoas jurídicas, índices de FK, prontuários 1-para-N, constraints diversas |
| `033`–`041` | Assinatura ICP-Brasil (A1/A3), status `finalizado`/`assinado`, artefatos de documento, dados profissionais |
| `042`–`045` | Finalidade de templates WhatsApp, remoção de suporte a OneDrive, múltiplas pessoas jurídicas por usuário |
| `046`–`050` | Códigos de paciente/PJ, índices de FK faltantes, preview de anexos, implantação legada (`implantacao_lotes`) |
| `051_multiusuario_whatsapp.sql` | Papéis (administrador/profissional/colaborador), convites de cadastro, WhatsApp exclusivo do administrador |
| `052_mensagem_fila_indices_restaurados.sql` | Restaura índices de `mensagem_fila` |
| `053_log_auditoria.sql` | `log_auditoria` — trilha de auditoria append-only |
| `054_financeiro.sql` | `operadoras`, `categorias_financeiras`, `transacoes_financeiras`, `transacao_agendamentos` |
| `055_indice_transacoes_criado_por.sql` | Índice em `transacoes_financeiras.criado_por` |
| `056_pops.sql` | Tabelas do módulo de Impressão de POPs |
| `057_indice_relatorio_atendimentos.sql` | Índice de suporte ao relatório de atendimentos |
| `058_finalidades_mensageria.sql` | 9 finalidades de mensagem WhatsApp com contratos de variáveis |
| `059_convites_usuario_telefone.sql` | Coluna `telefone` em convites de usuário |
| `060_documentos_codigo_verificacao_qr.sql` | `codigo_verificacao_qr` — segundo código para o protocolo VALIDAR/ITI |
| `061_paciente_anexos.sql` | `paciente_anexos` — anexos vinculados diretamente ao paciente, sem depender de agendamento |
| `062`–`065` | Cobrança via gateway em transações financeiras, credenciais de gateway, log de webhook e finalidade `envio_cobranca` |
| `066_codigos_verificacao_whatsapp.sql` | `codigos_verificacao_whatsapp` — código efêmero de redefinição de senha |
| `067`–`068` | `email_config` (Brevo); progresso de lotes de implantação |
| `069_primeiro_acesso_codigos_usados.sql` | `primeiro_acesso_codigos_usados` — uso único do código de primeiro acesso do `/identity/setup` |
| `070_wapp_templates_nome_idioma_unico.sql` | `wapp_templates` — uma linha por nome e idioma |
| `071_wapp_recebidas_numero_e164.sql` | `wapp_mensagens_recebidas` — número de origem com `+` e vínculo às pessoas já cadastradas |
| `072_mensagem_fila_entrega_leitura.sql` | `mensagem_fila` — colunas `entregue_em` e `lido_em` |
| `073_wapp_recebidas_lida_em.sql` | `wapp_mensagens_recebidas` — coluna `lida_em` e índice das não lidas |
| `074_pessoas_telefone_e164.sql` | `pessoas.telefone` convertido para E.164 quando a forma é inequívoca |
| `075_wapp_recebidas_perfil_nome.sql` | Coluna do nome do perfil nas mensagens recebidas do WhatsApp |
| `076_mensagem_fila_vincular_pessoa.sql` | Liga as mensagens enviadas antigas sem pessoa ao cadastro com o mesmo número |
| `077_wapp_recebidas_bsuid.sql` | `wapp_mensagens_recebidas` — coluna `bsuid` (identificador de quem escreve sem número) e índice |
| `078_implantacao_ocorrencias_tipo.sql` | `implantacao_ocorrencias` — coluna `tipo` (ocorrência sem valores do pacote; agrupa o diagnóstico e vai no CSV) |
| `079_documentos_importado.sql` | `documentos` — coluna `importado` (documento vindo do sistema anterior é somente leitura) |
| `080_implantacao_descartes.sql` | `implantacao_descartes` — registro do descarte autorizado das linhas com erro do pacote de implantação |
| `081_agendamentos_data_hora_formato_agenda.sql` | `agendamentos` — data e hora no formato da Agenda (`AAAA-MM-DDTHH:MM`), sem espaço nem segundos |
| `082_wapp_recebidas_midia.sql` | `wapp_mensagens_recebidas` — colunas da mídia recebida pelo WhatsApp (id, tipo, nome, tamanho, caminho, situação e tentativas do download) |
| `083_convites_pessoa.sql` | `convites_usuario` — coluna `pessoa_id` (convite ligado a uma pessoa já cadastrada) |
| `084_pessoas_mesclagem.sql` | `pessoas.mesclada_em_id` e `pacientes.mesclado_em_id` — marcas da mesclagem de cadastros (o que saiu aponta para o que ficou) |
| `085_pessoas_nao_duplicadas.sql` | `pessoas_nao_duplicadas` — pares de cadastros marcados como "Não é duplicidade" |
| `086_cobrancas_anteriores.sql` | `cobrancas_anteriores` — cobranças de gateway já limpas do lançamento, que o webhook ainda reconhece para dar baixa ou pedir conferência |
| `087_usuarios_sessao_versao.sql` | `usuarios.sessao_versao` — versão da sessão por usuário; Sair, Encerrar e troca de senha invalidam as cópias antigas do cookie |
| `088_ocorrencias_sem_dado_pessoal.sql` | `implantacao_ocorrencias.mensagem` — tira CPF, data de nascimento e telefone do texto das ocorrências de importação já gravadas |
| `089_implantacao_chave_permanente.sql` | `implantacao_origens` e `implantacao_chaves` — origem de cada base legada e chave permanente dos registros; nova importação da mesma origem pula o que já entrou |
| `090_implantacao_liga_desliga.sql` | `implantacao_config` — liga/desliga da importação de dados pelo card de Configurações (substitui `QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA`) |
| `091_marca_config.sql` | `marca_config` — nome do sistema escolhido pela tela Identidade do sistema |
| `092_marca_imagens.sql` | `marca_config.imagens_tela` e `imagens_versao` — imagens da marca aplicadas pela tela |
| `093_marca_imagens_arquivos.sql` | `marca_config.icone_arquivo` e `logo_arquivo` — nome original de cada imagem da marca aplicada pela tela |
| `094_pagamento_empresas_credenciais.sql` | `pagamento_empresas` e `pagamento_credenciais` — empresas de pagamento (Asaas) e credencial por titular (PF ou PJ), no máximo uma de cada ativa por usuário |
| `095_pagamento_emissor_clientes_envios.sql` | emissor no lançamento (`transacoes_financeiras.pagamento_credencial_id` e `emissor_tipo`), `pessoa_gateway_clientes`, `credencial_id` e `evento_id` em `pagamento_webhook_eventos` e `cobranca_envios` |
| `096_remove_usuario_pagamento_config.sql` | remove `usuario_pagamento_config` (credenciais da SumUp, descontinuada); as credenciais de pagamento ficam em `pagamento_credenciais` |
| `097_whatsapp_envio_por_bsuid.sql` | `mensagem_fila.bsuid_destino` e `pede_numero`, `wapp_mensagens_recebidas.numero_compartilhado` e `documento_aceites.bsuid` — resposta e pedido do número na conversa sem número |
| `098_tentativas_login.sql` | `tentativas_login` — tentativas de login por e-mail e endereço (sha256 dos dois), para o bloqueio de 15 minutos depois de 5 erros |

SQLite não suporta `ALTER COLUMN` com CHECK — para alterar constraints, a tabela é recriada seguindo o padrão da migration 027. Antes de criar uma nova migration, verificar a última numeração em `app/migrations/`.

---

## Startup (lifespan)

`run_migrations()` → `_verificar_icp_startup()` (não-fatal). Se o WhatsApp estiver configurado (`wapp_configurado`, lido do banco — não de env vars, desde a v1.25.0): dispatcher, templates_sync, scheduler e purge_loop iniciam como tasks asyncio. Shutdown cancela todas as tasks e fecha o `api_client`.

**Operações bloqueantes (v1.34.0):** geração de PDF (WeasyPrint), assinatura ICP (pyHanko) e verificação de senha (bcrypt) são executadas em thread pool via `services/pdf_utils.py`, para não bloquear o event loop e travar a aplicação para todos os usuários simultaneamente.

---

## Como Iniciar

### Ambiente de desenvolvimento (Windows)

**Requisitos:**
- Python 3.12+
- Dependências do sistema para WeasyPrint (GTK runtime para Windows)

```bat
:: Criar o venv e instalar dependências Python
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

:: Ligar a conferência de antes do commit (uma vez por clone; .githooks/pre-commit)
git config core.hooksPath .githooks

:: Conferir o WeasyPrint: gera um PDF pequeno; erro aqui indica o runtime do GTK ausente
.venv\Scripts\python.exe -c "import weasyprint; weasyprint.HTML(string='<p>ok</p>').write_pdf()"

:: Criar o .env (uma vez) e pôr em QUION_ADMIN_SECRET o valor que o 2º comando mostra; sem ele o sistema não inicia
copy .env.example .env
.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"

:: Código do primeiro cadastro (uma vez): anote o código e ponha no .env a linha QUION_PRIMEIRO_ACESSO_HASH= que o comando mostra
.venv\Scripts\python.exe deploy\codigo_primeiro_acesso.py

:: Desenvolvimento (inicia servidor + abre browser automaticamente)
run-dev.bat

:: Ou diretamente
.venv\Scripts\python.exe start.py              :: porta padrão 8000
.venv\Scripts\python.exe start.py --port 8001  :: porta alternativa
.venv\Scripts\python.exe start.py --no-browser :: sem abertura automática do browser
```

O servidor inicia em `http://127.0.0.1:8000`. Na primeira vez, cadastre o administrador em `http://127.0.0.1:8000/identity/setup`, com o código anotado; sem o `QUION_PRIMEIRO_ACESSO_HASH` no `.env`, essa tela fica bloqueada.

**Para testar com dados fictícios** (primeiro acesso, usuários dos três papéis e uma clínica inventada), siga [`docs/runbook_ambiente_teste_comunitario.md`](docs/runbook_ambiente_teste_comunitario.md).

### Modo VPS — cliente único (Linux)

Ubuntu 22.04, com nginx, systemd e Cloudflare na frente. Siga o passo a passo do seu caso, na ordem em que está:

- **Instalar por conta própria:** [`docs/runbook_instalacao_propria.md`](docs/runbook_instalacao_propria.md).
- **Servidor operado pela QiON** (Cloudflare + DigitalOcean): [`docs/runbook_deploy_producao_beta.md`](docs/runbook_deploy_producao_beta.md).

Os dois usam o `deploy/setup-vps.sh`, que só funciona com o código já em `/opt/qion`.

Alternativa assistida: workflows do GitHub Actions (`.github/workflows/deploy-classico.yml`) acionados manualmente via `gh workflow run`, que entram nos servidores como o usuário `qion-ci`, sem root (`docs/runbook_usuario_deploy.md`) — chave SSH e tokens Cloudflare como *secrets* do environment `producao`, restrito à `main`. Os runbooks acima seguem como referência canônica e caminho de fallback.

### Modo VPS — multi-cliente

Cada cliente tem conta própria no provedor (Vultr ou DigitalOcean) e recebe uma instância dedicada, criada de um Ubuntu 22.04 limpo com a base instalada pelo `cloud-init` (`deploy/preparar-base-cliente.sh`) via `deploy/provisionar_cliente_vultr.py` ou `deploy/provisionar_cliente.py` (DigitalOcean), com domínio próprio roteado por Cloudflare for SaaS (Custom Hostnames), sem repetir o runbook manual a cada novo cliente; o snapshot da conta é opcional. Alternativa assistida: `.github/workflows/deploy-multicliente.yml`. Runbooks completos: `docs/runbook_deploy_multicliente_vultr.md` e `docs/runbook_deploy_multicliente.md`.

---

## Variáveis de Ambiente (`.env`)

Copie `.env.example` para `.env` e preencha conforme o ambiente. Referência completa: `docs/manual_configuracao.md`.

| Variável | Descrição |
|---|---|
| `QUION_HOST` / `QUION_PORT` | Bind do servidor (padrão `127.0.0.1:8000`) |
| `QUION_TIMEOUT_FASE1` / `QUION_TIMEOUT_FASE2` | Timeouts de inicialização (banco / resposta em `/health`) |
| `QUION_DATA_DIR` | Diretório de dados (db + uploads); sem ela, fallback `<raiz>/data/` |
| `QUION_CONTACT_EMAIL` | E-mail enviado como User-Agent nas requisições de geocodificação (Nominatim) |
| `QUION_ADMIN_SECRET` | Segredo que assina a sessão, com 32 caracteres ou mais — obrigatório: sem ele o sistema não inicia |
| `QUION_SESSION_TTL_HORAS` | TTL da sessão autenticada (padrão 8h; 168 recomendado para VPS) |
| `QUION_SECURE_COOKIES` | `true` em produção HTTPS/VPS — ativa flag Secure e muda comportamento de logout (v1.24.6+) |
| `QUION_PUBLIC_BASE_URL` | URL pública base (ex.: `https://app.qion.site`) — usada no QR Code/link do PDF assinado ICP e na validação VALIDAR/ITI; vazia por padrão (usa o bind interno em desenvolvimento local) |
| `QUION_WAPP_TOKEN` / `QUION_WAPP_PHONE_ID` / `QUION_WAPP_VERIFY_TOKEN` / `QUION_WAPP_WEBHOOK_SECRET` / `QUION_WAPP_WABA_ID` | **Legado** — config agora reside no banco (v1.25.0+); migráveis com `scripts/migrar_whatsapp_env_para_db.py` |
| `QUION_WAPP_FERNET_KEY` | Chave Fernet para o token WhatsApp cifrado no banco (gerada automaticamente) |
| `QUION_ICP_FERNET_KEY` | Chave Fernet para certificado A1 (gerada automaticamente) |
| `QUION_PAGAMENTOS_FERNET_KEY` | Chave Fernet para as credenciais do Asaas cifradas no banco (cobrança por link de pagamento) |
| `QUION_COBRANCA_HABILITADA` | `true` liga a cobrança por link de pagamento (Asaas) neste servidor; sem ela, a cobrança fica desligada |
| `QUION_EMAIL_FERNET_KEY` | Chave Fernet para as credenciais Brevo cifradas no banco (recuperação de senha por e-mail) |
| `QUION_PRIMEIRO_ACESSO_HASH` | Hash SHA-256 do código de primeiro acesso do `/identity/setup` (uso único); gerado pelos provisionadores |
| `QUION_IMPLANTACAO_SUPORTE_EMAIL` | E-mail do suporte QiON notificado ao fim de migrações `--executar` pelo autoatendimento |
| `QUION_MARCA_NOME` | Nome exibido no sistema (padrão `QiON`); forks trocam o nome; o administrador pode trocar pela tela (Configurações → Identidade do sistema), que vale sobre esta variável |
| `QUION_SUPORTE_NOME` | Nome de quem dá suporte à instalação (padrão `QiON`) |
| `QUION_MARCA_DIR` | Pasta com os arquivos de marca que substitui `app/static/img/marca/` (forks); o administrador pode trocar as imagens pela tela (Configurações → Identidade do sistema), que valem sobre esta pasta |
| `QUION_CODIGO_FONTE_URL` | Endereço do código-fonte na página `/sobre` (padrão: repositório oficial); forks apontam para o próprio |
| `QUION_TSA_URL` | URL da Autoridade de Carimbo do Tempo (padrão: ITI Gov.br) |
| `QUION_ICP_TRUST_BUNDLE_PATH` | Caminho para bundle PEM da cadeia ICP-Brasil |
| `QUION_ICP_CHAIN_URL` | URL do ZIP da cadeia ICP-Brasil, usada por `scripts/icp_bundle.py build` (URL volátil — preferir `--from-dir`/`--from-archive`) |

---

## Testes

```bash
.venv/Scripts/python.exe -m pytest -n auto              # suite completa em paralelo (pytest-xdist) — padrão do gate antes do push
.venv/Scripts/python.exe -m pytest -p no:xdist          # suite completa em série — diagnóstico de falha que só aparece em paralelo
.venv/Scripts/python.exe -m pytest tests/routers/ -q    # apenas routers
.venv/Scripts/python.exe -m pytest -k "whatsapp" -v     # filtro por nome
.venv/Scripts/python.exe -m pytest -m "not integration" # exclui testes de integração ponta a ponta (tests/integration/)
.venv/Scripts/python.exe -m pytest --cov=app.repositories --cov-report=term-missing tests/repositories/  # cobertura de repositórios
.venv/Scripts/python.exe scripts/check_conformance.py   # verificação canônica dos 10 domínios (UI/JS/HTML/Backend/Python/PDF/Deploy/Licenciamento/Testes/Casos)
# Linux/macOS: troque .venv/Scripts/python.exe por .venv/bin/python
```

`conftest.py` define `QUION_TESTING=true` antes de qualquer import de `app.*`: o `lifespan` de `app/main.py` pula `run_migrations()`, a verificação ICP e os 4 loops assíncronos do WhatsApp (dispatcher, sincronização de templates, scheduler, purge), garantindo que a suíte nunca acesse `data/qion.db` nem faça chamadas de rede. Timeout global de 30s por teste (`pytest-timeout`) converte travamentos em falhas diagnosticáveis. `app/repositories/` é a área com maior prioridade de cobertura (SQL puro, sem ORM), sem gate de cobertura mínima configurado no CI/hooks. Consolidação de cada lote: testes afetados + `.venv/Scripts/python.exe scripts/check_conformance.py`, e a suíte completa com `.venv/Scripts/python.exe -m pytest -n auto` antes do push (regra T6 do `CLAUDE.md`).

---

## Assinatura Digital ICP-Brasil

O QiON implementa assinatura digital de documentos clínicos no padrão PAdES (PDF) via ICP-Brasil, com nível de assinatura progressivo no startup: B-B → B-T (+ TSA) → B-LT/LTV (+ bundle).

**Tipos de certificado suportados:**

| Tipo | Armazenamento | Disponibilidade |
|---|---|---|
| A1 | PKCS#12 cifrado com Fernet no `QUION_DATA_DIR` | Todas as instalações |
| A3 | Token USB físico via PKCS#11 | Descontinuado — importação desabilitada |

> Certificados A3 (token/smart card) foram descontinuados junto com o aplicativo desktop: a tela de certificado não oferece importação, `POST /identity/certificado/importar-a3` responde 403 e o código PKCS#11 e a dependência `python-pkcs11` foram removidos. A assinatura digital usa só certificado A1.

**Cadeia de confiança (bundle ICP-Brasil):** o arquivo em `QUION_ICP_TRUST_BUNDLE_PATH` contém os certificados raiz e intermediários das Autoridades Certificadoras do ITI. Deve ser atualizado mensalmente.

```bash
# Baixar e instalar bundle inicial
python scripts/icp_bundle.py deploy --out /var/qion/data/icp_brasil_bundle.pem

# Instalar atualização mensal automática (dia 1 de cada mês, 03:00)
python scripts/icp_schedule.py install

# Verificar estado do bundle
python scripts/icp_bundle.py validate
```

**Ciclo de status de um documento:**

```
rascunho → finalizado → assinado (ICP-Brasil) → cancelado
```

Botão "Assinar" só aparece com certificado ativo. Validação básica (offline) verifica integridade criptográfica contra o bundle local; validação completa PAdES-LT (requer internet) verifica revogação (OCSP/CRL) e timestamp TSA.

**Verificação pública (v1.45.0+):** `/documentos/{id}/verificar` aceita requisições sem sessão desde que o parâmetro `?hash=` corresponda ao hash de assinatura (comparação resistente a timing attack); sem sessão e sem hash correto, a resposta é 404 idêntica à de documento inexistente, evitando enumeração de IDs. **Protocolo VALIDAR/ITI (v1.46.0+):** rota dedicada `GET /documentos/{id}/validar-qr/{hash}` implementa os três métodos oficiais do guia do desenvolvedor ITI (Colar URL, Ler QR Code, resposta JSON `application/validador-iti+json`), com `CORSMiddleware` restrito aos domínios oficiais do ITI.

---

## WhatsApp Business API

Integração direta com a Meta Cloud API (Graph API v25.0, sem intermediários), subpacote `app/whatsapp/` (15 módulos: `api_client`, `audit_log`, `dispatcher`, `exceptions`, `fila_telefone`, `finalidades`, `lgpd`, `midias`, `optin_manager`, `phone_validator`, `rate_limiter`, `retry_policy`, `scheduler`, `templates_sync`, `webhook_handler`).

- **Dispatcher** — worker assíncrono com polling a cada 30s, backoff exponencial, retry até 5 tentativas
- **Rate limiter** — 50 msgs/s com ajuste por qualidade WABA (green/yellow/red)
- **Webhook handler** — validação HMAC-SHA256, timing-attack resistente; payloads cifrados com Fernet (LGPD)
- **Opt-in manager** — HARD-BLOCK síncrono: nenhuma mensagem é enfileirada sem consentimento registrado
- **Finalidades (v1.37.0)** — 9 finalidades de mensagem com contratos de variáveis validados (`confirmacao_agendamento`, `lembrete_consulta`, `envio_documento`, `envio_documento_com_aceite`, `resposta_janela_24h`, `mensagem_texto_livre`, `nova_senha`, `convite`, `recuperacao_senha`); templates HSM vinculados 1-para-1 por finalidade
- **Templates HSM** — cache local com sincronização automática; apenas templates `APPROVED` aparecem no formulário
- **Interface de chat** — `/mensageria/chat` (layout de duas colunas) e painel flutuante `#global-drawer`, acessível de qualquer tela, com largura redimensionável e persistida
- **Config** — cifrada com Fernet, persistida no banco (migration 051), exclusiva do administrador; aplica no próximo ciclo do worker sem reiniciar

**Webhook URL de produção:** `https://<dominio>/whatsapp/webhook`. O webhook só é recebido por instância publicada com domínio HTTPS.

---

## Deploy em Produção

| Camada | Fornecedor | Função |
|---|---|---|
| Compute | Vultr ou DigitalOcean | VPS Ubuntu 22.04 rodando o QiON (uma instância por cliente, na conta do próprio cliente no provedor) |
| Edge | Cloudflare | DNS, SSL, WAF, DDoS, proteção de login e Bot Fight Mode; Custom Hostnames (Cloudflare for SaaS) no modo multi-cliente |
| SSL origin | Cloudflare Origin CA | Certificado TLS no VPS |

Guias completos: `docs/runbook_deploy_producao_beta.md` (cliente único) e `docs/runbook_deploy_multicliente_vultr.md` e `docs/runbook_deploy_multicliente.md` (instância dedicada por cliente, na conta do próprio cliente, com `deploy/provisionar_cliente_vultr.py` ou `deploy/provisionar_cliente.py`). São ferramentas da operação gerenciada da QiON: veja a seção "Projeto aberto e operação da QiON", abaixo.

**Pipeline assistido (v1.52.1):** workflows do GitHub Actions (`.github/workflows/deploy-classico.yml` e `deploy-multicliente.yml`), acionados manualmente via `gh workflow run`, com chave SSH e tokens Cloudflare como *secrets* do environment `producao`, restrito à `main`. Não substitui os procedimentos manuais de `rsync`/`ssh`, que seguem como referência canônica e caminho de fallback; não há deploy automático por push. Em CI rodam só a conformidade canônica (`.github/workflows/conformidade.yml`), sem suíte de testes (`pytest`). O verificador diário de certificados TLS roda no repositório privado de operação (`qion-operacao`), não neste; aqui fica só `deploy/verificar_certificados.py`.

### Backup

`deploy/backup.sh` executa diariamente via cron: backup atômico do SQLite via `.backup` (seguro em WAL mode), retenção de 30 dias em `/var/qion/backups/`, com envio para Backblaze B2 quando configurado.
Os logs do backup e da manutenção do SQLite são rotacionados toda semana (`deploy/logrotate-qion.conf`).

---

## Conformidade Canônica

Todo o front-end e o acesso a dados do QiON seguem padrões canônicos vinculantes, verificados por **10 domínios** (não 11 — CRUD/lista gerenciável e as regras BR* não são domínios à parte: são as mesmas specs fiscalizadas pelos verificadores HTML e Backend abaixo), todos amarrados por `scripts/check_conformance.py` (saída 0 = conforme):

| Domínio | Padrão | Verificador |
|---|---|---|
| UI/CSS | `docs/design_system.md` | `scripts/check_ui_conformance.py` |
| JavaScript | `docs/js_architecture.md` | `scripts/check_js_conformance.py` |
| HTML/Jinja2 (inclui regras CR* de CRUD/lista gerenciável e L* de navegação por âncora — não são domínios separados) | `docs/template_architecture.md` + `docs/especificacao_crud_lista_gerenciavel.md` | `scripts/check_html_conformance.py` (famílias H*, CR*, L*) |
| Backend/Repositórios (inclui regras BR* de CRUD/lista gerenciável) | `docs/especificacao_crud_lista_gerenciavel.md` §5.1/§5.2/§6/§6.4 | `scripts/check_backend_conformance.py` (regras BR*) |
| Python (lint + duplicação) | `pyproject.toml` `[tool.ruff]` + duplicação de função/SQL (`scripts/_dup_detect.py`) | `scripts/check_python_conformance.py` (wrapper de `ruff check .` e `ruff format --check .`) |
| PDF/Papelaria | `docs/papelaria_documentos.md` | `scripts/check_pdf_conformance.py` (regras PDF1/PDF2) |
| Deploy/Certificados | `docs/runbook_deploy_multicliente.md` | `scripts/check_deploy_conformance.py` (regras DP1 e DP2) |
| Licenciamento | `docs/licenciamento.md` (+ `REUSE.toml`) | `scripts/check_licenca_conformance.py` (regras LC1–LC5) |
| Testes | `CLAUDE.md` § Padrões Canônicos de Testes | `scripts/check_tests_conformance.py` (regras T1–T5) |
| Casos de teste manual | `docs/especificacao_testes_manuais_qion.md` §3.1 (`tests/manual/`) | `scripts/check_casos_conformance.py` (regras CT1–CT4) |

Regra BR\*: filtros LIKE em colunas de texto usam `normalize(col) LIKE normalize(?)` — nunca `LIKE ?` puro. Regra H11: todo `<button>`, `<form>` ou `<select>` com `hx-post`/`hx-put` exige `hx-disabled-elt="this"`, prevenindo envio duplicado.

```bash
# Verifica conformidade completa (deve retornar saída 0)
.venv/Scripts/python.exe scripts/check_conformance.py
```

**Enforcement automático:** `CLAUDE.md` + `.claude/settings.json` — hook `PostToolUse` em `Edit|Write|MultiEdit` roteia por caminho/extensão do arquivo tocado para os domínios aplicáveis e bloqueia com exit 2 em violação; hook `Stop` roda a checagem agregada — além de `.githooks/pre-commit`. No `PostToolUse` o ruff ignora F401 (import sem uso) e F821 (nome indefinido), que o `Stop` e o `pre-commit` conferem (exceção descrita em `docs/padroes_canonicos.md` §2). Freshness lembretes complementares: `check_auditoria_estatica_freshness.py`, `check_changelog_tags_freshness.py`, `check_cloudflare_ips_freshness.py`, `check_whatsapp_api_freshness.py`.

---

## Documentação Técnica

| Documento | Conteúdo |
|---|---|
| `docs/padroes_canonicos.md` | Amarrador dos padrões canônicos — leia antes de qualquer tarefa de UI |
| `docs/design_system.md` | Tokens CSS, componentes, regras de layout e formulários |
| `docs/js_architecture.md` | Padrão `window.QiON`, módulos JS, regras de script |
| `docs/template_architecture.md` | Herança Jinja2, macros, partials HTMX |
| `docs/especificacao_crud_lista_gerenciavel.md` | Padrão CRUD + regras BR\*/CR\*/L\* de busca, paginação e navegação |
| `docs/especificacao_identity_multiusuario.md` | Papéis, permissões, convites, gestão de usuários |
| `docs/especificacao_agendamento_multiusuario.md` | Agenda por profissional, campo responsável |
| `docs/especificacao_financeiro.md` | Fluxo de caixa, categorias, operadoras, comissões |
| `docs/especificacao_impressao_pops.md` | Módulo de Impressão de POPs |
| `docs/especificacao_perfil_clinico.md` / `especificacao_galeria_imagem.md` | Perfil clínico e galeria de anexos |
| `docs/especificacao_rotinas_importacao.md` | Motor de importação CSV |
| `docs/especificacao_testes_manuais_qion.md` / `protocolo_gestao_defeitos_qion.md` | Metodologia de testes manuais e gestão de defeitos |
| `docs/runbook_ambiente_teste_comunitario.md` | Testar no próprio computador, com dados fictícios: instalação, usuários, dados, o que dá para testar e como recomeçar |
| `docs/runbook_instalacao_propria.md` | Instalar e operar por conta própria, sem a operação da QiON: tamanho do servidor, instalação, backup e atualização |
| `docs/runbook_deploy_producao_beta.md` | Deploy VPS cliente único: Cloudflare + DigitalOcean |
| `docs/runbook_deploy_multicliente.md` | Deploy VPS multi-cliente na DigitalOcean: instância dedicada por cliente + Cloudflare for SaaS |
| `docs/runbook_deploy_multicliente_vultr.md` | Deploy VPS multi-cliente na Vultr (espelho do runbook DigitalOcean) |
| `docs/manual_configuracao.md` | Referência completa de variáveis de ambiente |
| `docs/manual_implantacao.md` | Migração de dados de sistema legado |
| `docs/runbook_importacao_legado.md` | Testes e janela definitiva da importação do legado, por cliente |
| `CLAUDE.md` | Diretrizes vinculantes para o Claude Code |
| `CHANGELOG.md` | Histórico de versões (formato Keep a Changelog) |

`docs/` também reúne pareceres técnicos (`parecer_tecnico_*.md`), relatórios de auditoria (`relatorio_*.md`), runbooks operacionais (`runbook_*.md`) e um conjunto extenso de prompts executáveis (`prompt_*.md`) usados como referência de implementações pontuais — consultar antes de criar um novo prompt para o mesmo problema. Os casos de teste manual ficam em `tests/manual/`, e o resultado de cada rodada, nas Issues.

No repositório público, `docs/archive/` e os `prompt_*.md` (exceto os listados em `publicacao/prompts_publicos.txt`) não são publicados: são o histórico interno de decisões, e as referências a eles em código e docs ficam só como rastreabilidade.

## Projeto aberto e operação da QiON

O QiON tem duas camadas, sem ligação operacional entre si:

- **Projeto aberto:** o código deste repositório, sob a AGPL-3.0-or-later. Qualquer pessoa pode instalar e operar a própria instância, e quem instala responde por ela: servidor, atualizações, cópias de segurança, segurança e dados dos pacientes (`NOTICE`).
- **Operação gerenciada da QiON:** o serviço que a QiON presta aos próprios clientes, por contrato. As ferramentas dessa operação são os scripts de `deploy/`, os workflows `.github/workflows/deploy-*.yml` e os runbooks `docs/runbook_deploy_*.md`: usam contas, domínios, chaves e segredos da QiON (por exemplo, a zona `qion.site` na Cloudflare) e só alcançam os servidores que a QiON administra.

A QiON não tem acesso a instalações feitas por terceiros. O sistema (pasta `app/`) não traz conta, chave nem endereço da QiON configurado de fábrica: e-mail, WhatsApp, pagamentos e backup usam as contas de quem instala, e o único endereço da QiON é o do código-fonte, na página `/sobre`. Quem instala por conta própria segue o [`docs/runbook_instalacao_propria.md`](docs/runbook_instalacao_propria.md), que diz o que usar e o que adaptar das ferramentas de `deploy/` (veja também [`deploy/README.md`](deploy/README.md)). Falhas de segurança no código seguem o [`SECURITY.md`](SECURITY.md).

## Licença e contribuição

- **Código:** AGPL-3.0-or-later (`LICENSE`).
- **Documentação:** CC BY-SA 4.0 (os `.md` de `docs/` e da raiz).
- **Marca QiON** (nome, logotipos e ícones): não licenciada; forks trocam o nome com `QUION_MARCA_NOME` e os arquivos com `QUION_MARCA_DIR` (ver `docs/licenciamento.md`).
- **Titular dos direitos:** C S VALERIO & CIA (código, documentação e marca); autor: Augusto César Almeida Modesto.
- **Página `/sobre`** (pública, link no menu e no login): versão, suporte, `NOTICE`, textos da licença, dos componentes de terceiros e da marca, e o endereço do código-fonte (`QUION_CODIGO_FONTE_URL`).

A licença de cada arquivo está em [`REUSE.toml`](REUSE.toml); veja também [`LICENSE`](LICENSE), [`NOTICE`](NOTICE) e [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Para contribuir, leia [`CONTRIBUTING.md`](CONTRIBUTING.md), o [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) e o [`SECURITY.md`](SECURITY.md). Contribuições exigem DCO (`git commit -s`).
