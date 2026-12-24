# Especificação Técnica — Interface "Perfil Clínico"

**Status:** revisão técnica (substitui `Especificacao_Perfil_Clinico_v2.md`)
**Stack de referência:** FastAPI + Jinja2 + HTMX + SQLite (padrão Router → Service → Repository)

---

## 0. Resumo das correções em relação à v2

A v2 foi auditada contra o schema real (`app/migrations/001…045`), os routers/repositories existentes e `docs/especificacao_crud_lista_gerenciavel.md`. Os pontos abaixo foram corrigidos — cada um está detalhado e referenciado nas seções correspondentes.

| # | Problema na v2 | Correção |
|---|---|---|
| 1 | Não definia a rota da própria interface "Perfil Clínico" — só listava páginas de origem do botão | Adicionada rota nova explícita (§2), com decisão a confirmar sobre o path |
| 2 | `servicos.nome` | Coluna correta é `servicos.descricao` (`servicos.codigo` é o código). `nome` não existe na tabela (`app/migrations/003_servicos.sql`) |
| 3 | Aba Documentos descrevia `status` como tendo o valor `assinado_icp` | O `CHECK` real (migration 038) é `('rascunho','finalizado','assinado','cancelado')`. `assinado_icp` é um valor de `documentos_arquivos.tipo`, tabela diferente |
| 4 | Coluna `documentos.assinado` descrita como "assinatura ICP-Brasil" | É a flag de **finalização interna** (mapeia para `status='finalizado'`), não a assinatura ICP — ver nota D3 em `038_documentos_status_finalizado.sql` |
| 5 | Aba Arquivos/Galeria | Escopo confirmado: apenas `agendamento_anexos`. A tabela `prontuario_anexos` existe no schema, mas foi deliberadamente excluída desta especificação (decisão do usuário) |
| 6 | "Paginação canônica (ex: infinite scroll)" | O padrão canônico do QiON é paginação numerada via `paginar()` (`app/utils.py:45`) + `partials/paginacao.html`, não infinite scroll (`docs/especificacao_crud_lista_gerenciavel.md`) |
| 7 | "`caminho_arquivo` deve ser resolvido via `paths_frozen.py` e `QUION_DATA_DIR`" | O caminho já é gravado **absoluto** no momento do upload (`app/services/atendimento.py`, `_pasta_anexos()`, que devolve `pasta_quion() / "anexos"`). Consumo é direto: `Path(anexo["caminho_arquivo"]).exists()` + `FileResponse` (`app/routers/atendimento.py:946-951`) |
| 8 | "Considerar a cifragem Fernet mencionada no README" para o corpo das mensagens | `mensagem_fila.corpo` é gravado em **texto plano**. O Fernet (`app/whatsapp/lgpd.py`) cifra apenas o payload bruto do webhook recebido (`wapp_mensagens_recebidas`, purgado em 90 dias) — mecanismo distinto, não se aplica à leitura de `mensagem_fila` |
| 9 | "Idade calculada... no backend ou frontend" (ambíguo) | Não existe cálculo de idade em nenhuma camada hoje (verificado em `app/utils.py`, `app/static/js/modules/format.js`). Decisão obrigatória: implementar no backend (service), formato fixo |
| 10 | Badge de status descrito como genérico | Já existe macro canônica `ui.status_badge(status, domain)` (`app/templates/partials/_macros/ui.html:38`) + filtro `fmt_status` + classe CSS `.status-badge` (`app/static/css/tables.css:58`) — reaproveitar, não criar novo |
| 11 | Visualizador de imagem da Galeria descrito como "componente customizado... ou biblioteca JS leve" | Não existe lightbox no projeto hoje. Já existe infraestrutura de modal genérica `QiON.UI.abrirModal/fecharModal` (`app/static/js/modules/ui.js`, seção "Modal helpers") — construir sobre ela, não do zero *(Superado em 16/11/2026: o visualizador mostra imagens e PDF; ver §3.4.)* |
| 12 | Query de "Evolução" descrita como se já existisse pronta | `repo.listar_prontuarios(paciente_id, ...)` existia (`app/repositories/prontuarios.py:4-31`; função da época, removida pelo item 1.45 do painel "Backlog Achados de Uso" — a aba usa `contar_evolucao_paciente`/`listar_evolucao_paciente`) mas **não** fazia JOIN com `agendamento_servicos`/`servicos`/`profissional` — precisa ser estendida, não recriada do zero |
| 13 | `/pacientes/{id}` listado como ponto de acesso, mas a rota já renderiza `pacientes/detalhes.html` com o mesmo cabeçalho demográfico proposto | Conflito não resolvido na v2. Tratado como decisão a confirmar (§5) |

---

## 1. Visão Geral

A interface **Perfil Clínico** consolida, em uma única tela com navegação por abas, as informações de um paciente hoje espalhadas entre `atendimento`, `prontuarios`, `documentos`, `mensageria` e os anexos de agendamento/prontuário. Segue a arquitetura **Router → Service → Repository** e a stack do QiON (FastAPI + Jinja2 + HTMX + SQLite puro).

O objetivo é dar ao profissional de saúde acesso rápido e contextualizado ao histórico clínico do paciente, sem navegar entre módulos distintos.

---

## 2. Rota da Interface e Pontos de Acesso

### 2.1 Rota nova (não existe hoje)

A v2 não definia onde a interface em si seria servida — apenas onde o botão de entrada apareceria. Isso precisa ser decidido antes de qualquer implementação (ver §5, Decisão D1). Recomendação:

| Método | Caminho | Retorna |
|---|---|---|
| `GET` | `/pacientes/{paciente_id}/perfil-clinico` | página completa (`templates/pacientes/perfil_clinico.html`), aba "Evolução" pré-carregada |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/evolucao` | partial HTMX (lista paginada) |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/agendamentos` | partial HTMX |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/documentos` | partial HTMX |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/mensagens` | partial HTMX |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/arquivos` | partial HTMX |
| `GET` | `/pacientes/{paciente_id}/perfil-clinico/galeria` | partial HTMX |

Justificativa: o router `pacientes` já existe com prefixo `/pacientes` (`app/main.py:137`) e já resolve `paciente_id` diretamente — é o domínio mais natural para hospedar a rota, evitando duplicar lógica de resolução de `paciente_id` a partir de `agendamento_id`/`prontuario_id` (essa resolução acontece apenas na **construção do link do botão**, nas páginas de origem — não na rota do Perfil Clínico em si).

### 2.2 Pontos de acesso (botão "Perfil Clínico")

O botão deve ser adicionado aos templates abaixo, todos confirmados existentes. O link sempre aponta para `/pacientes/{paciente_id}/perfil-clinico`; o `paciente_id` é resolvido no **service** da página de origem (já disponível em todos os casos, pois cada handler já carrega o registro relacionado).

| Template / Rota de origem | Handler confirmado | Resolução de `paciente_id` |
| :--- | :--- | :--- |
| `GET /atendimento/{agendamento_id}` | `app/routers/atendimento.py:395` (`detalhes`) | já disponível em `ag_dict["paciente_id"]` |
| `GET /prontuarios/novo/{agendamento_id}` | `app/routers/prontuarios.py:241` | via `agendamentos.paciente_id` |
| `GET /prontuarios/agendamento/{agendamento_id}` | `app/routers/prontuarios.py:212` | via `agendamentos.paciente_id` |
| `GET /prontuarios/{prontuario_id}/editar` | `app/routers/prontuarios.py:310` | já disponível em `prontuarios.paciente_id` (retornado por `buscar_por_id`) |
| `GET /prontuarios/{prontuario_id}` | `app/routers/prontuarios.py:281` | idem |
| `GET /prontuarios/{prontuario_id}/assinar` | `app/routers/prontuarios.py:410` | idem |
| `GET /pacientes/{paciente_id}` | `app/routers/pacientes.py:129` (`pacientes/detalhes.html`) | é o próprio `paciente_id` — ver Decisão D2 (§5) sobre sobreposição de conteúdo |

**Nota de implementação:** toda resolução de `paciente_id` a partir de `agendamento_id`/`prontuario_id` já é feita pelos repositories existentes (`buscar_agendamento_por_id`, `prontuarios.buscar_por_id`) — não é necessário criar consultas novas para isso, apenas reaproveitar o `paciente_id` já presente no contexto de cada página.

---

## 3. Estrutura da Interface

### 3.1 Cabeçalho Fixo (Header)

Dados obtidos via `JOIN pacientes pa ON pa.id = ... JOIN pessoas pe ON pe.id = pa.pessoa_id` (mesmo padrão usado em `app/repositories/prontuarios.py:24-25`):

* **Nome completo:** `pessoas.nome_completo`
* **Sexo:** `pessoas.sexo` (`'M'|'F'|'X'`) — mapear para rótulo como já feito em `app/templates/pacientes/detalhes.html:23` (`{'M':'Masculino','F':'Feminino','X':'Outro'}`)
* **Data de nascimento:** `pessoas.data_nascimento`, formatada com o filtro Jinja existente `fmt_data` (`app/utils.py:60`, registrado em `app/jinja_filters.py:106`) — não reimplementar formatação de data
* **Idade calculada:** não existe hoje em nenhuma camada do projeto (verificado em `app/utils.py` e `app/static/js/modules/format.js`). **Implementar no backend**, como função utilitária em `app/utils.py` (ex.: `def calcular_idade(data_nascimento: str) -> int | None`), chamada no service da rota `/pacientes/{paciente_id}/perfil-clinico` e passada pronta ao template — evita duplicar a lógica em JS e mantém SSR consistente com o resto do projeto. Tratar `data_nascimento` nulo (campo é opcional em `pessoas`).

### 3.2 Abas de Navegação (partials HTMX)

Cada aba é um partial HTMX carregado sob demanda, seguindo a rota correspondente definida em §2.1.

#### Aba 1 — Evolução

Linha do tempo de prontuários vinculados a agendamentos.

* **Paginação e busca:** seguir o padrão canônico de `docs/especificacao_crud_lista_gerenciavel.md` — paginação numerada via `paginar(total, page)` (`app/utils.py:45`) + `partials/paginacao.html`, não infinite scroll. Busca textual sobre `prontuarios.data_atendimento` e `prontuarios.conteudo` usando `normalize(coluna) LIKE normalize(?)` (nunca `LIKE ?` puro — regra **BR1/BR2** do verificador `scripts/check_backend_conformance.py`; função registrada em `app/database.py:23`).
* **Base de implementação:** `repo.listar_prontuarios(paciente_id, ...)` existia (`app/repositories/prontuarios.py:4-31`; função da época, removida pelo item 1.45 do painel "Backlog Achados de Uso" — a implementação ficou em `contar_evolucao_paciente`/`listar_evolucao_paciente`) e já fazia `JOIN pacientes`/`JOIN pessoas`. Precisa ser **estendida** (não recriada) para incluir:
  * `JOIN agendamentos ag ON ag.id = pr.agendamento_id` (para `data_hora_inicio`, `status`)
  * `agendamento_servicos` + `servicos` (coluna correta: `servicos.descricao`, não `servicos.nome` — `app/migrations/003_servicos.sql:6`) para a lista de serviços
  * `usuarios` (via `ag.usuario_id`) + `pessoas` (via `usuarios.pessoa_id`) para o nome do profissional, e `profissional` (via `usuarios.id = profissional.usuario_id`, FK `UNIQUE` — `app/migrations/034_profissional.sql`) para `especialidade`/`identidade`
* **Card (item da lista):**
  * **Header:** `agendamentos.data_hora_inicio` (via `fmt_data`/`fmt_dt`) + badge de status usando a macro existente `ui.status_badge(agendamento.status, 'agendamento')` (macro em `app/templates/partials/_macros/ui.html:38`; domínio `'agendamento'` já registrado em `app/jinja_filters.py:53-63`) — reaproveitar o padrão já usado em `app/templates/atendimento/agendamentos/detalhes.html:31`, não criar CSS novo.
  * **Body:** `prontuarios.conteudo`; se houver múltiplos prontuários por agendamento, listar em ordem (`listar_por_agendamento` já ordena por `criado_em ASC` — `app/repositories/prontuarios.py:46`). Indicar `prontuarios.assinado` (assinatura interna SHA-256, independente da assinatura ICP de documentos).
  * **Footer:** serviços (`servicos.descricao`, via `agendamento_servicos`) + profissional (`pessoas.nome_completo` + `profissional.especialidade` + `profissional.identidade`).

#### Aba 2 — Agendamentos

* **Fonte:** `agendamentos`, filtro `paciente_id`.
* **Colunas:** `data_hora_inicio`, `tipo` (coluna existe desde `app/migrations/016_agendamentos_tipo.sql`), `status` (badge via `ui.status_badge`), `observacoes`.
* **Paginação:** padrão canônico (§3.1 da `especificacao_crud_lista_gerenciavel.md`), igual à Aba 1.

#### Aba 3 — Documentos

* **Fonte:** `documentos`, filtro `documentos.pessoa_id` (resolvido via `pacientes.pessoa_id` — atenção: é `pessoa_id`, não `paciente_id`, porque `documentos` referencia `pessoas` diretamente, conforme `app/migrations/006_documentos.sql:19` e a função `listar_documentos(pessoa_id, status, ...)` da época, removida em 17/11/2026 — item 1.17 do painel "Backlog Achados de Uso"; a aba usa `listar_documentos_paginado`).
* **Ciclo de vida real (corrigido):** `status` ∈ `('rascunho','finalizado','assinado','cancelado')` — `assinado` é o estado final ICP-Brasil (`app/migrations/038_documentos_status_finalizado.sql`). A coluna booleana `documentos.assinado`/`assinado_em`/`hash_assinatura` representa a **finalização interna** (equivalente a `status='finalizado'`), não a assinatura ICP — não usar essa flag como indicador de "assinado ICP-Brasil" na UI. Para badge de status, usar `ui.status_badge(documento.status, 'doc')`, já em uso em `app/templates/documentos/visualizar.html:45` e `app/templates/partials/documentos/lista.html:19`.
* **Exibição:** `titulo`, `data_hora_emissao`, badge de `status`.

#### Aba 4 — Mensagens

* **Fonte:** `mensagem_fila`, filtro `pessoa_id`. Repositories existentes para reaproveitar: `listar_fila_wapp` (`app/repositories/mensageria.py`); a `listar_mensagens` da época foi removida pelo item 1.45 do painel "Backlog Achados de Uso" — a aba usa `contar_fila`/`listar_fila_paginada`, por `contar_mensagens_paciente`/`listar_mensagens_paciente` (`app/services/pessoas.py`).
* **Exibição:** `corpo`, `agendado_para`/`enviado_em`, badge de `status` via `ui.status_badge(msg.status, 'mensageria')` (domínio já registrado em `app/jinja_filters.py:64-70`, valores `pendente|processando|enviado|falhou|cancelado`).
* **LGPD/segurança (corrigido):** `mensagem_fila.corpo` é gravado em **texto plano** — não há cifragem Fernet sobre o corpo da mensagem enfileirada. O Fernet do projeto (`app/whatsapp/lgpd.py`) cifra apenas o payload bruto de webhooks **recebidos**, persistido em `wapp_mensagens_recebidas` e purgado automaticamente após 90 dias (`executar_purge_lgpd`). Para esta aba, o cuidado de LGPD é de **controle de acesso** (sistema é monousuário, então o risco é exposição em tela/print, não vazamento por outro usuário) — não há ação de descriptografia necessária para exibir o histórico.

#### Aba 5 — Arquivos

* **Fonte:** `agendamento_anexos`, filtro `agendamento_id IN (SELECT id FROM agendamentos WHERE paciente_id = ?)`. Repository existente para reaproveitar como referência: `listar_anexos(agendamento_id, conn)` (`app/repositories/atendimento.py:440-447`) — precisa de uma nova função agregando por `paciente_id` em vez de `agendamento_id` único.
* **Escopo:** apenas `agendamento_anexos`. A tabela `prontuario_anexos` (estrutura equivalente, FK para `prontuarios`) existe no schema (`app/migrations/005_prontuarios.sql:35-46`), mas está fora do escopo desta aba por decisão do usuário — não incluir via `UNION` nem em revisões futuras sem nova solicitação explícita.
* **Download:** o `caminho_arquivo` já é gravado **absoluto** no upload (`_pasta_anexos()`, que devolve `pasta_quion() / "anexos"`, `app/services/atendimento.py`). Não é necessário resolver via `QUION_DATA_DIR` em tempo de leitura — seguir exatamente o padrão de `baixar_anexo` (`app/routers/atendimento.py:929-951`): checar `Path(caminho_arquivo).exists()` e retornar `FileResponse`.
* **Ordenação:** decrescente por `agendamentos.data_hora_inicio`.

#### Aba 6 — Galeria

* **Fonte e filtro:** mesma lógica da Aba 5 (apenas `agendamento_anexos`), com filtro adicional `mime_type LIKE 'image/%'`.
* **Exibição:** grid de miniaturas com `nome_arquivo_original`.
* **Visualizador:** não existe lightbox/galeria no projeto hoje (confirmado — nenhuma ocorrência em `app/static/js/` ou `app/templates/`). Construir um novo módulo de página (`app/static/js/pages/perfil-clinico-galeria.js`, seguindo o padrão dos 14 JS de página já existentes), mas **reaproveitando a infraestrutura de modal genérica já existente** — `QiON.UI.abrirModal`/`fecharModal` (`app/static/js/modules/ui.js`, seção "Modal helpers") — em vez de introduzir uma biblioteca externa ou componente totalmente novo.

### 3.3 Acesso aos dados das abas (revisão de 12/11/2026)

Regra definida por Augusto (achado 13): quem pode abrir o Perfil Clínico de um paciente vê todos os dados vinculados a ele, qualquer que seja o papel. Administrador e colaborador abrem o Perfil Clínico de qualquer paciente; o profissional, do paciente com quem tem ao menos um agendamento próprio (`_acesso_permitido` em `app/routers/pacientes.py`).

* As listas das 6 abas não filtram por profissional.
* Documentos: a tela `documentos/{id}` (só leitura), o PDF e o PDF assinado (ICP-Brasil) de qualquer profissional do paciente (`pode_ler_documento` em `app/services/documentos.py`).
* Arquivos e Galeria: miniatura e download dos anexos de agendamento de qualquer profissional do paciente (`_pode_ler_anexos` em `app/routers/atendimento.py`). Enviar e remover anexo seguem só do dono da agenda, do colaborador e do administrador.
* Galeria: o botão "Ver agendamento" do visualizador só aparece para quem abre a tela do atendimento (dono da agenda, colaborador e administrador), porque essa tela é de trabalho, com ações; os dados do agendamento seguem na aba Agendamentos.

### 3.4 Visualizador de imagens e PDF (revisão de 16/11/2026)

Decisões de Augusto (achado 14):

* A Galeria mostra imagens e PDFs (`mime_type LIKE 'image/%'` ou `application/pdf`), com a mesma regra de antes: anexos diretos do paciente e anexos de atendimentos concluídos. O PDF aparece com ícone no lugar da miniatura. Substitui o critério da D3 da seção 5.
* O visualizador (`partials/visualizador_arquivos.html` e `app/static/js/pages/perfil-clinico-galeria.js`) fica na página do Perfil Clínico, fora das abas, na tela do agendamento (`atendimento/agendamentos/detalhes.html`) e no cadastro do paciente (`pacientes/detalhes.html`, desde o item 1.34). As abas Arquivos e Galeria, a tabela de anexos do agendamento (em qualquer status) e a tabela de anexos diretos do cadastro do paciente abrem o arquivo nele pelo botão "Visualizar" ou pela miniatura; o visualizador percorre os arquivos da lista aberta.
* O PDF é mostrado pelo leitor do próprio navegador, num quadro. Zoom, giro, brilho, contraste, inverter e comparar valem só para imagem e ficam escondidos no PDF. "Abrir em nova aba" e "Baixar" ficam sempre disponíveis (o leitor de PDF de alguns celulares não mostra o arquivo dentro da página).
* As rotas `.../anexos/{id}/preview` respondem com `Content-Disposition: inline` e `X-Content-Type-Options: nosniff`; as rotas `.../baixar` seguem como download. As 6 rotas de anexo (preview, miniatura e download, nos agendamentos e no cadastro do paciente) respondem com `Cache-Control: private, no-store`: o navegador não guarda o arquivo (item 24.112).
* As funções de dados da Galeria se chamam `contar_galeria_por_paciente`/`listar_galeria_por_paciente` (`app/repositories/atendimento.py`) e `contar_galeria_paciente`/`listar_galeria_paciente` (`app/services/pessoas.py`) desde 17/11/2026 (item 1.35 do painel "Backlog Achados de Uso"): o nome antigo dizia "imagens", mas elas trazem também PDF.

### 3.5 Vídeo na Galeria e anexos fora do service worker (revisão de 24/11/2026)

Decisão de Augusto (item 3.47 do painel "Backlog Integração WhatsApp Business"):

* A Galeria mostra também vídeo `.mp4` (`video/mp4`, aceito nos anexos desde o item 24.85 do Backlog QiON), nos dois ramos (anexos diretos e anexos de atendimentos concluídos), com ícone no lugar da miniatura. O áudio recebido pelo WhatsApp e anexado como `.mp4` entra pela mesma regra. Os outros tipos seguem fora. Substitui, quanto aos tipos, o primeiro item da §3.4.
* O botão "Visualizar" das listas (macro `botao_visualizar`, `partials/_macros/visualizador.html`) vale também para `.mp4`. No visualizador, o vídeo toca num `<video controls preload="metadata">` servido pela rota `.../anexos/{id}/preview` (inline; o `FileResponse` atende o pedido em pedaços, `Range`/206). Zoom, giro, brilho, contraste, inverter e comparar ficam escondidos, como no PDF; o vídeo para ao trocar de arquivo e ao fechar. "Abrir em nova aba" e "Baixar" seguem disponíveis.
* O service worker (`app/static/js/sw.js`, `SHELL_V` `v22`) não intercepta `/(pacientes|atendimento)/{id}/anexos/{id}/(preview|baixar)`: a resposta em pedaços não entra no cache do navegador e arquivo clínico não fica guardado nele. Sem conexão, esses arquivos não abrem.

---

## 4. Considerações de Arquitetura e Banco de Dados

* **Acesso a dados:** toda consulta via `repositories/`, SQL puro `sqlite3`, com `PRAGMA foreign_keys=ON` e `journal_mode=WAL` (já configurados globalmente em `app/database.py` — não reconfigurar por conexão). Escritas (se houver, ex.: futura edição inline) usam `BEGIN IMMEDIATE`.
* **Nomenclatura de tabelas (corrigida):** `agendamento_servicos`, `mensagem_fila`, `agendamento_anexos`, `documentos_arquivos`, `profissional` — todas confirmadas em `app/migrations/`. (`prontuario_anexos` existe no schema mas está fora do escopo desta especificação — ver §3.2, Aba 5.)
* **Índices existentes (confirmados — não recriar):** `idx_agendamentos_paciente` (`app/migrations/023_indexes_faltantes.sql:5-6`), `idx_prontuarios_paciente` (`app/migrations/022_fk_indexes.sql:22-23`, recriado em `027_prontuarios_multi.sql:34`), `idx_documentos_pessoa` (migration 038), `idx_agendamento_anexos_agend` (migration 028). Os JOINs adicionais propostos para a Aba 1 (`agendamento_servicos`, `usuarios`, `profissional`) já têm índice de FK cobrindo `agendamento_servicos.agendamento_id` (migration 028); `profissional.usuario_id` é `UNIQUE`, portanto já indexado. Se necessário, qualquer índice novo deve usar a próxima numeração livre: **046** (após `045_multiplas_pessoas_juridicas.sql`).
* **Normalização de texto:** `normalize(s)` (`app/database.py:23`) em toda busca textual, sempre como `normalize(coluna) LIKE normalize(?)` — nunca `LIKE ?` puro nem `LIKE '%' || ? || '%'` sem normalização (regras BR1/BR2, `scripts/check_backend_conformance.py`).
* **Resolução de caminhos de arquivo:** ver correção no item 7 do §0 e na Aba 5 (§3.2) — caminho absoluto gravado no upload, sem resolução adicional na leitura.
* **Frontend:** cada aba é um partial HTMX independente, carregado sob demanda (`hx-get` + `hx-trigger="revealed"` ou clique na aba), seguindo a filosofia HTMX do projeto.

---

## 5. Decisões a Confirmar

| # | Decisão | Recomendação (default) |
|---|---|---|
| **D1** | Path da rota nova do Perfil Clínico | `/pacientes/{paciente_id}/perfil-clinico` (e subrotas por aba) — domínio `pacientes` já resolve `paciente_id` nativamente |
| **D2** | Sobreposição entre `/pacientes/{id}` (página administrativa/cadastral existente, `pacientes/detalhes.html`) e o novo Perfil Clínico (visão clínica consolidada) | Manter as duas páginas distintas: `/pacientes/{id}` continua sendo o cadastro (dados pessoais/endereço, ações de editar/desativar); `/pacientes/{id}/perfil-clinico` é a nova visão clínica. Adicionar botão "Perfil Clínico" em `pacientes/detalhes.html` e botão "Cadastro do Paciente" no cabeçalho do Perfil Clínico, evitando duplicar campos de edição |
| **D3** | Critério de "imagem" na Galeria | Usar `mime_type LIKE 'image/%'` (já confirmado existente na coluna), conforme proposto na v2 *(Substituída em 16/11/2026 pela §3.4: a Galeria mostra imagens e PDF.)* |

---

## 6. Arquivos de Referência (leitura obrigatória antes de implementar)

* `app/repositories/prontuarios.py` — base da query de Evolução a estender
* `app/repositories/atendimento.py:106-121,200-211,440-451` — padrão de `buscar_agendamento_por_id`, `listar_servicos_agendamento`, `listar_anexos`
* `app/repositories/documentos.py` — `listar_documentos_paginado` (a `listar_documentos(pessoa_id, ...)` citada na v2 foi removida em 17/11/2026, item 1.17)
* `app/repositories/mensageria.py` — `contar_fila`, `listar_fila_paginada`, `listar_fila_wapp` (a `listar_mensagens` citada na v2 foi removida, item 1.45)
* `app/migrations/002_pessoas.sql`, `004_atendimento.sql`, `005_prontuarios.sql`, `006_documentos.sql` + `038_documentos_status_finalizado.sql`, `034_profissional.sql`, `041_mensagem_fila_doc_arquivo.sql`
* `app/templates/partials/_macros/ui.html` — macro `status_badge`
* `app/static/js/modules/ui.js` — `QiON.UI.abrirModal/fecharModal`
* `app/utils.py` — `paginar`, `fmt_data`, `fmt_dt` (local para adicionar `calcular_idade`)
* `docs/especificacao_crud_lista_gerenciavel.md` — anatomia canônica de lista/paginação/busca
* `docs/design_system.md`, `docs/js_architecture.md`, `docs/template_architecture.md`, `docs/padroes_canonicos.md`

---

## 7. Checklist de Conformidade (antes de considerar a especificação pronta para virar prompt de execução)

- [ ] D1–D3 confirmadas pelo usuário
- [ ] Numeração da próxima migration validada (`046` no momento desta revisão — confirmar antes de implementar)
- [ ] Nenhuma nova consulta usa `LIKE` sem `normalize()`
- [ ] Badges reutilizam `ui.status_badge`, sem CSS novo de status
- [ ] Nenhum `style=""` estático ou `<script>`/`onclick` inline nos novos templates
- [ ] `python scripts/check_conformance.py` retorna 0 ao final de cada lote de implementação
