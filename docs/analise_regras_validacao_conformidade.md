# Análise, Correção e Plano de Formalização — Regras de Verificação de Conformidade (QiON)

> Documento gerado pela Cowork a partir da análise do `regras_validacao_conformidade.md` enviado por
> Augusto, cruzado linha a linha contra o estado real do repositório `C:\Dev\qion` em 2026-08-26
> (`docs/*.md`, `scripts/check_*_conformance.py`, `CLAUDE.md`, `pyproject.toml`, memória Cowork
> `qion-claude-code-prompt-model.md`/`qion-overview.md`). Toda afirmação abaixo cita `arquivo:linha`
> real — nada foi inferido sem verificação direta do código/documento fonte.

---

## 1. Achados críticos (resumo executivo)

1. **A matriz enviada cobre 6 domínios; o projeto real tem 7.** `docs/padroes_canonicos.md:9-16`
   declara **PDF/Papelaria** (`docs/papelaria_documentos.md` → `scripts/check_pdf_conformance.py`,
   regras `PDF1`/`PDF2`) como uma das "sete fontes de verdade". A matriz enviada não o menciona em
   nenhum lugar.
2. **Quatro regras já existem no código e são referenciadas em `CLAUDE.md`, mas não aparecem na
   matriz:** `L1`–`L4` (`scripts/check_html_conformance.py:951-1073`, citadas em
   `CLAUDE.md:70` — "regras L1-L4"). `L1` (aria-live em container de lista) e `L4` (`_anchor=` em
   "← Voltar") **já implementam parcialmente** o que a matriz reintroduz como `H13` e como parte de
   `§8`/`§8.1`. Também falta `GF1` (`docs/design_system.md:1037`).
3. **O domínio JavaScript é o mais crítico: metade das regras já "canônicas" não tem verificador
   nenhum.** `docs/js_architecture.md:36-42` já declara `J1`–`J7` como "verificadas por
   `scripts/check_js_conformance.py`" — mas o verificador real (`scripts/check_js_conformance.py`)
   não implementa códigos `J*` algum; roda 4 checagens letradas (A/B/C/D) que só cobrem `J1`, `J2` e,
   parcialmente e como **aviso não-bloqueante**, `J5`. `J3`, `J4`, `J6`, `J7` são hoje **documentação
   sem aplicação** — a lacuna mais grave encontrada, porque já é reivindicada como implementada.
4. **Dois erros factuais na matriz** sobre `CR5`/`CR12`: a implementação real de `CR5`
   (`scripts/check_html_conformance.py:415-421`) diz explicitamente que TomSelect **nunca foi
   vendorizado** no projeto e que `data-tomselect` **não é** um escape hatch válido — o oposto do que
   a matriz descreve ("select dinâmico ... com `data-tomselect`"). Isso invalida `CR5` e `CR12` como
   escritas na matriz; ver §4.5.
5. **Uma regra da matriz está no domínio errado:** `CR11` ("ORDER BY com tiebreaker estável") é uma
   regra de SQL/repositório — pertence a `check_backend_conformance.py` (`BR*`), não a
   `check_html_conformance.py` (`CR*`). Viola o princípio de "fronteiras de escopo sem sobreposição"
   que o próprio `docs/padroes_canonicos.md:22-24` e `CLAUDE.md` estabelecem.
6. **Duas regras propostas colidem com decisões arquiteturais já registradas como deliberadamente
   *não* automatizáveis:** `A1` (async×sync) duplica `docs/padroes_canonicos.md § 6`, que já afirma
   textualmente *"não existe verificador automático para ela ... regra de julgamento, não de
   sintaxe"*. `§4.7 Posse` (matriz, domínio 4) duplica `docs/padroes_canonicos.md § 1`, que também
   afirma *"não é verificada por `check_backend_conformance.py`: o padrão é semântico ... fica como
   regra vinculante de checklist/code review"*. Tratar essas regras como "vinculantes via
   verificador" sem revisar essa decisão prévia seria contradizer uma escolha de design já
   deliberada e documentada. **Decisão de Augusto (revisão deste documento): manter `A1` como
   doutrina de julgamento — não automatizar. O prompt 8 opcional de §7.2 fica descartado.**
7. **Duplicata interna na matriz:** `R9` e `R14` são a mesma regra, palavra por palavra.
8. **O "Ciclo de aprendizado coevolutivo (3 fases)" da matriz não é um processo novo — é uma
   especialização do padrão canônico *supremo* já declarado por Augusto em 2026-08-18** (memória
   `qion-claude-code-prompt-model.md`, ver §6 abaixo). Hoje os dois textos não se referenciam; sem
   uma reconciliação explícita, correm o risco de divergir como duas doutrinas paralelas.

O restante do documento detalha cada achado com evidência e propõe o texto corrigido da matriz, a
revisão do ciclo, e o plano de execução.

---

## 2. Metodologia

Cada regra da matriz enviada foi cruzada contra três fontes independentes por domínio:

| Fonte | Papel |
|---|---|
| `docs/design_system.md`, `docs/js_architecture.md`, `docs/template_architecture.md`, `docs/especificacao_crud_lista_gerenciavel.md` | O que está **documentado** como canônico |
| `scripts/check_ui_conformance.py`, `check_js_conformance.py`, `check_html_conformance.py`, `check_backend_conformance.py`, `check_python_conformance.py`, `check_pdf_conformance.py` | O que está **implementado** (a definição operacional de "vinculante" no projeto, per `docs/padroes_canonicos.md:74-75`: *"O documento define a intenção; o verificador define a verdade"*) |
| `CLAUDE.md`, `pyproject.toml [tool.ruff]` | Onde a exigência é **imposta** (constituição + hooks + pre-commit) |

Cada regra da matriz foi classificada em uma de cinco categorias: **✅ já implementada** (doc + verificador
batem), **📄 só documentada** (doc existe, verificador não), **🆕 lacuna total** (nem doc nem
verificador), **⚠️ sobreposição/erro** (conflita ou duplica algo já existente), **🚫 não-automatizável
por decisão prévia** (existe doutrina explícita dizendo o contrário).

---

## 3. Lacunas por domínio (regras propostas sem verificador correspondente)

### 3.1 UI/CSS — `docs/design_system.md` → `check_ui_conformance.py`

Documentado e implementado hoje: **R1–R9 + GF1** (`design_system.md:1029-1037`;
`check_ui_conformance.py: check_r1..check_r9, check_r8_aria, check_r8_focus, check_gf1`).

| Regra da matriz | Status | Nota |
|---|---|---|
| R1–R9 | ✅ já implementada | — |
| GF1 (`input[type=search]` em `forms.css`) | — | **ausente da matriz enviada**; deve ser listada |
| R10–R13, R15, R16 | 🆕 lacuna total | Não documentadas em `design_system.md`, sem verificador |
| R14 | ⚠️ duplicata | Idêntica a R9 (ver §4.1) — remover |

### 3.2 JavaScript — `docs/js_architecture.md` → `check_js_conformance.py`

Documentado (`js_architecture.md:36-42`): J1–J7. Implementado de fato
(`check_js_conformance.py`, checks A/B/C/D, sem códigos `J*`):

| Regra da matriz | Status | Nota |
|---|---|---|
| J1 (sem `var`) | ✅ já implementada | = check A |
| J2 (sem `<script>` inline) | ✅ já implementada | = check B |
| J5 (sem código morto) | ✅ decidido — mantém como está | check D existe e é **aviso**, não falha o build. **Decisão de Augusto: manter como aviso não-bloqueante.** Nenhuma ação de verificador necessária |
| **J3** (namespace `QiON.<Modulo>`) | 📄 só documentada | **zero verificação** apesar de `js_architecture.md` afirmar o contrário |
| **J4** (alias global p/ handlers inline) | 📄 só documentada | idem |
| **J6** (idempotência HTMX) | 📄 só documentada | idem |
| **J7** (PWA/versão de cache em `sw.js`) | 📄 só documentada | idem |
| J8–J14 | 🆕 lacuna total | nem documentadas em `js_architecture.md`, nem implementadas — **exceto J8, ver §4.4 (duplicata com H15)** |

### 3.3 HTML/Jinja2 — `docs/template_architecture.md` → `check_html_conformance.py`

Documentado e implementado: **H1–H12** (`template_architecture.md:24-56`;
`check_html_conformance.py: check_h1..check_h12`). Implementado mas **não documentado em
`template_architecture.md` nem presente na matriz**: **L1–L4** (só citadas em `CLAUDE.md:70`).

| Regra da matriz | Status | Nota |
|---|---|---|
| H1–H12 | ✅ já implementada | — |
| L1–L4 | — | **ausentes da matriz**; devem ser incorporadas (ver §3.3.1) |
| H13 (aria-live em container dinâmico HTMX) | ⚠️ sobreposição | Redundante com `L1`, que já cobre o caso de listas gerenciáveis (`check_l1`, `check_html_conformance.py:951-967`). Ver §4.2 — recomendação: **estender L1**, não criar H13 paralela |
| H14 (sem comentário HTML com código morto) | 🆕 lacuna total | — |
| H15 (redefinida — lógica DOM inline em `on*`) | ✅ implementada (Prompt 3/7) | O texto original ("`data-*`, nunca `on*`" / idêntica a J8) **estava incorreto**: banir `on*` conflita com `J3`/`J4`, que sancionam ~91 chamadas simples reais. Redefinida para flagrar só lógica solta no atributo (não chamada nomeada) — ver §4.4 e `template_architecture.md` § H15. `check_h15` |
| H16 (`hx-indicator` em toda mutação) | ✅ implementada (Prompt 3/7) como aviso não-bloqueante; **44 pontos fechados na Onda 1** (rótulo de texto contextual, sem componente de spinner novo) — `check_h16` agora 0 avisos |
| H17 (cache-busting em `<img>` de `/static/`) | 🆕 lacuna total (genuína) | `H10` hoje **só** cobre `<link>`/`<script>` (`STATIC_ASSET_RE`, `check_html_conformance.py:812-816`) — regex não casa `<img>`. Não é duplicata; é extensão real. |
| H18 (duplicação de partial ≥10 linhas) | ✅ implementada (Prompt 6/7); Onda 5 extraiu 7 dos 44 (`prompt_onda5_backlog_h18ack_4pares_lote12`); Onda 6 removeu 15 (H19/filter-bar, `prompt_onda6_backlog_h19_filterbar_lote13`); Onda 7 removeu 11 (6 famílias independentes, `prompt_onda7_backlog_h18ack_5familias_lote14`); Onda 8 removeu os 7 pares dos 3 clusters restantes (`prompt_onda8_backlog_h18ack_3clusters_lote15`) | `check_h18` via `scripts/_dup_detect.find_sliding_window_duplicates`; 2 spans extraídos no Prompt 6/7 + 7 pares na Onda 5 + 15 pares (Bloco A do H19) na Onda 6 + 11 pares na Onda 7 + 7 pares (editor de modelo, categoria/PJ, profissional form) na Onda 8, **4 pares** em `H18_ACK` (3 cross-domínio `pacientes`↔`pessoas`; `identity/{setup,aceitar_convite}` bloqueado por H5/H9/R9). Cobre CR13 — ver §7.3 |
| H19 (reuso de `.filter-bar` via macro) | 🟡 parcial — Onda 6 (`prompt_onda6_backlog_h19_filterbar_lote13`) | Macro canônica `ui.filter_bar(...)` criada em `partials/_macros/ui.html`; **Bloco A** (6 templates da clique H18_ACK: `agendamentos/index`, `documentos/index`, `documentos/lista_pessoa`, `mensageria/fila/index`, `partials/pacientes/perfil_clinico/{agendamentos,documentos}`) migrado — 15 pares saíram do `H18_ACK`. **Bloco B** (12 templates com `<select>`, 2º intervalo de data, paginação, filtros por entidade/ação — `atendimento/agendamentos/relatorio`, `financeiro/lote` [2 blocos], `financeiro/transacoes/index`, `identity/auditoria/index`, `mensageria/{audit-log,mensagens-recebidas,optin}/index`, `partials/pacientes/perfil_clinico/{arquivos,evolucao,galeria,mensagens}`, `pops/index`) fica para uma Onda futura (não é um dos 11 itens originais; a Onda 7 fechou outras 6 famílias de H18, não o Bloco B). Sem checker dedicado novo: a re-inclusão inline de qualquer form do Bloco A volta a disparar H18 contra `ui.html` (o próprio H18 guarda a regressão); uma regra genérica "`filter-bar` ⇒ macro" falsaria nos 12 do Bloco B |

**3.3.1 — L1–L4, como devem entrar na matriz corrigida** (descrição fiel ao código):

- **L1** — todo `<div id="...">` que envolve um `{% include "partials/**/*lista*.html" %}` deve ter
  `aria-live` na própria tag (`check_html_conformance.py:951-967`).
- **L2** — todo `<tr>` gerado dentro de `{% for %}` (ou em `linha.html`/`*_linha.html`) deve ter
  `id="{slug}-row-{id}"` (`check_html_conformance.py:970-994`).
- **L3** — botão "Limpar" de busca/filtro via `onclick` (deveria usar `data-clear`) — complementa CR1,
  que só olha dentro de `.search-bar` (`check_html_conformance.py:997-1005`).
- **L4** — link "← Voltar" (href literal, escopo: `documentos/`, `mensageria/fila`,
  `financeiro/operadoras|categorias|transacoes`) em página de registro (`detalhe.html`, `form.html`,
  etc.) sem `_anchor=` (`check_html_conformance.py:1008-1032`).

### 3.4 CRUD/Lista gerenciável — `especificacao_crud_lista_gerenciavel.md` → `check_html_conformance.py` (CR*)

Implementado: **CR1–CR9** (`check_html_conformance.py: check_cr1..check_cr9`; CR9 no Prompt 4/7). A
matriz enviada descreve CR4–CR8 mas **pula CR1–CR3** sem mencioná-las.

| Regra da matriz | Status | Nota |
|---|---|---|
| CR1 (onclick em search-bar) | — | **ausente da matriz**; existe e deve ser documentada |
| CR2 (`#busca` sem aria-label) | — | idem |
| CR3 (`data-clear` sem aria-label) | — | idem |
| CR4–CR8 | ✅ já implementada | descrições da matriz batem, exceto CR5 (ver §4.5) |
| CR9 | ✅ implementada (Prompt 4/7) | `check_cr9` — `hx-target` obrigatório em todo `hx-get` de ação de lista; exclui widgets de autocarregamento (`hx-trigger` `load`/`revealed`/`every`/`from:`) |
| CR10 | ✅ implementada (Onda 2) — sem verificador próprio | Caminho genérico de toast escolhido por Augusto: `app/utils.py::aplicar_toast()` (headers `X-Toast-Success`/`X-Toast-Warning`/`X-Toast-Error` percent-encoded) + listener de `htmx.js` reescrito para ler os três independentes do status. `flashErro` removido (3 emissores migrados, listener e `#flash-servicos` apagados). Auditoria dos 49 `hx-post/put/delete`: 8 já usam `HX-Retarget` (intocados), categoria C (erro já em JSON `erro`/`detail`) coberta pelo fallback do listener, categorias B/D corrigidas ponto a ponto. Ver §9 |
| CR13 | ✅ coberta por H18 (Prompt 6/7) — sem verificador próprio | Caso de H18 filtrado por "mesmo domínio + span com `<tr`". Ver §4 e `especificacao_crud_lista_gerenciavel.md § 12` |
| CR14 | ✅ implementada (Onda 4 do backlog) | `check_cr14()` em `check_python_conformance.py` — `_dup_detect.dedupe_blocks` sobre o **corpo** de handlers de rota de `app/routers/*.py`, `min_lines=4`, `# noqa: CR14`. Família real: `post_importar_*_analisar` (7 handlers/6 routers) → `app/routers/_importacao.py`; `buscar_modelos` (documentos/prontuarios) → `app/routers/_modelos.py`. `pacientes×pessoas buscar` avaliado e **não** extraído (ver §9). Cauda BR9 não é falso positivo (compara corpo inteiro) |
| CR11 (ORDER BY com tiebreaker) | ⚠️ domínio errado | É regra de repositório/SQL — pertence a `BR*`/`check_backend_conformance.py`, não a `CR*`. Ver §4.3 |
| CR12 (`data-tomselect` em select estático ≥10 opções) | ❌ abandonada | Erro factual, mesma base equivocada de CR5 (ver §4.5) — **decisão de Augusto: abandonar a regra**, não formalizar |

### 3.5 Backend/Repositórios — `especificacao_crud_lista_gerenciavel.md` → `check_backend_conformance.py` (BR*)

Implementado: **BR1–BR4** (`check_backend_conformance.py: check_br1..check_br4`, escopo:
`app/repositories/*.py` para BR1/BR2, `app/routers/*.py` para BR3, `app/services/*.py` para BR4).

| Regra da matriz | Status | Nota |
|---|---|---|
| BR1–BR4 | ✅ já implementada | descrições da matriz batem |
| BR5, BR6, BR8, BR9 | 🆕 lacuna total | regexáveis com esforço moderado |
| BR7 (uploads de sistema também via `pasta_quion()`) | ⚠️ possível não-lacuna | O regex de BR4 (`STATIC_UPLOADS_RE`, `check_backend_conformance.py:100`) já varre **todo** `app/services/*.py` — se os uploads de sistema (editor de imagem, logomarca) já estão em serviços cobertos por BR4, BR7 pode já estar coberto na prática. **Confirmar com uma varredura antes de escrever código novo** (mesma disciplina de "testar antes do prompt" já usada em CR6/H12 — ver memória `qion-claude-code-prompt-model.md`) — pode virar só uma nota de escopo em vez de regra nova |
| BR10, BR11 | ✅ implementadas (Prompt 6/7) | `check_br10` (função de service ≥4 linhas duplicada) e `check_br11` (query SQL ≥40 chars cross-file em repositories) via `_dup_detect`. 2+2 violações reais corrigidas por extração |
| §4.7 Posse (matriz, item avulso no domínio 4) | 🚫 não-automatizável por decisão prévia | Ver §4.6 |

### 3.6 Python (lint) — `pyproject.toml [tool.ruff]` → `check_python_conformance.py`

`E/W/F/I/UP/B` já cobertas — `pyproject.toml:7` tem `select = ["E", "W", "F", "I", "UP", "B"]`,
exatamente a lista que a matriz cita. Não são lacuna.

| Regra da matriz | Status | Nota |
|---|---|---|
| E/W/F/I/UP/B | ✅ já implementada | via ruff, nenhuma ação necessária |
| A1 (async só para não-bloqueante) | 🚫 não-automatizável — decisão confirmada | Duplica `docs/padroes_canonicos.md § 6` — ver §4.6. **Decisão de Augusto: manter como doutrina de julgamento.** |
| A2 (imports internos absolutos) | ✅ implementada (Prompt 7/7) | Via `TID252` nativo do ruff — sem código Python custom: `pyproject.toml [tool.ruff.lint] select` inclui `"TID"` + `[tool.ruff.lint.flake8-tidy-imports] ban-relative-imports = "all"`. `ruff check .` confirmou **0 violações** no repositório (incl. `app/whatsapp/`) — regra é enforcement preventivo, não corrigiu nenhum código existente |
| A3, A4 | ✅ implementadas (Prompt 6/7) | `check_a3`/`check_a4` em `check_python_conformance.py` (agora `ruff` + checks custom). Generalização de BR10/BR11 p/ todo `app/` exceto `repositories/` (A3) e p/ query SQL em `.execute()` (A4). Ver `padroes_canonicos.md § 12` |

### 3.7 PDF/Papelaria — `docs/papelaria_documentos.md` → `check_pdf_conformance.py`

**Ausente da matriz enviada por completo.** Já implementado: **PDF1** (hex cru fora de `:root` em
`pdf.css`) e **PDF2** (`{{ var | safe }}` sem allowlist em template WeasyPrint) —
`check_pdf_conformance.py:44-84`. Deve ser incorporado como 7º domínio na matriz corrigida (§5), sem
necessidade de nova regra — já é 100% coberto.

---

## 4. Sobreposições, inconsistências e erros factuais

### 4.1 Duplicata interna: R9 = R14

> R9 — "tokens.css + components.css carregados em páginas auth standalone, públicas e de erro"
> R14 — "páginas standalone (auth, pública, erro) incluem tokens.css e components.css"

Mesma regra, mesma implementação (`check_ui_conformance.py:335-343`, `"R9"` como único código de
saída). **Correção: remover R14 da numeração; renumerar as demais regras novas de UI/CSS a partir de
R10 sem buraco.**

### 4.2 H13 (proposta) vs. L1 (já existente)

A matriz descreve H13 como "`aria-live=\"polite\"` em containers de conteúdo dinâmico HTMX (listas,
resultados)". O `check_l1()` real (`check_html_conformance.py:951-967`) já implementa exatamente
essa ideia, mas com escopo mais estreito: só dispara para `<div id="...">` que envolve um
`{% include %}` de partial cujo nome contém `lista`. **Recomendação: não criar H13 como regra nova
e paralela — generalizar `check_l1()`** para cobrir qualquer container HTMX-dinâmico (não só listas
via include; também resultados de busca renderizados inline, contadores, etc.), preservando o nome
`L1` (é regra de `design_system.md § Navegação por âncora`, não de `template_architecture.md`) e
documentando a extensão no mesmo lugar onde L1 já vive. Isso evita dois verificadores checando a
mesma coisa com IDs diferentes.

### 4.3 CR11 no domínio errado

"CR11 — listagens com paginação usam `ORDER BY` com tiebreaker estável (ex.: `id DESC`)" é uma regra
sobre a query SQL, não sobre HTML. `docs/padroes_canonicos.md:22-24` estabelece fronteiras de escopo
explícitas ("SQL em repositórios → Backend. Não trate o mesmo problema em dois domínios") e
`check_html_conformance.py` não tem acesso ao SQL dos repositórios de qualquer forma — a regra é
fisicamente inimplementável nesse verificador. **Correção: mover para o domínio Backend, renomeada
`BR12` (ou o próximo código livre após a formalização de BR5–BR11), verificada por
`check_backend_conformance.py` varrendo `app/repositories/*.py` por `ORDER BY` sem coluna final
determinística (ex.: sem `id`/chave primária no fim da cláusula).**

### 4.4 J8 (matriz, domínio JS) = H15 (matriz, domínio HTML)

> J8 — "nenhum atributo `on*` em elementos HTML (ex.: `onclick`, `onchange`)"
> H15 — "elementos que dependem de JS usam `data-*`, nunca `on*`"

Mesma checagem (ausência de atributos `on*` em templates), proposta duas vezes sob domínios e
verificadores diferentes. `check_js_conformance.py` já faz uma contagem informativa de `onclick=`
(check C) hoje — mas atributos `on*` **vivem no arquivo `.html`**, não no `.js`; pela própria regra
de fronteira do projeto ("conteúdo de `<script>` é do domínio JS; estrutura ... é do domínio HTML"),
o dono natural é **H15** (`check_html_conformance.py`). **Correção: remover J8 da lista de JS;
manter só H15. `check_js_conformance.py` mantém a contagem informativa de `onclick=` (check C) como
sinal auxiliar, mas o verificador vinculante/bloqueante desta regra é H15.**

> **Atualização (Prompt 3/7):** o texto acima ("nenhum atributo `on*`" / "`data-*`, nunca `on*`")
> estava **incorreto**. Bani-lo por completo contradiz `J3`/`J4` (`check_js_conformance.py`, já
> vinculantes desde o Prompt 2), que **exigem e validam** as ~91 chamadas simples reais de
> `onclick=`/`onchange=` em `app/templates/` (padrão sancionado: chamada a função nomeada com alias
> global). `H15` foi **redefinida** e implementada como `check_h15`: flagra só **lógica de
> manipulação de DOM escrita direto no atributo** (atribuição de propriedade, 2+ statements) em vez
> de extraída para função nomeada — preservando as chamadas sancionadas por `J4`. Ver
> `docs/template_architecture.md` § H15.

> **Atualização (itens 24.120 e 24.136):** a `J4` passou a proibir qualquer `on*=` nos templates, e a `H15` saiu do
> verificador. As menções à `H15` neste documento são o registro da época.

### 4.5 CR5 e CR12 citam uma tecnologia que não existe no projeto (TomSelect)

A matriz descreve:
> CR5 — "`<select>` dinâmico (loop Jinja sobre consulta ao banco) com `data-tomselect`"
> CR12 — "`<select>` estático com ≥10 opções usa `data-tomselect`"

O comentário do `check_cr5()` real (`check_html_conformance.py:415-421`) é explícito e categórico:

> *"`data-tomselect` não é um escape hatch válido (TomSelect nunca foi vendorizado no projeto;
> `initTomSelect()` sempre foi um no-op silencioso). ... precisa ser migrado para o padrão de busca-
> por-digitação (typeahead)."*

Ou seja: a regra real é o **oposto** do que a matriz descreve — nenhum `<select>` dinâmico deve
"ganhar `data-tomselect`"; deve deixar de ser `<select>` e virar um campo de busca-por-digitação
(o mesmo padrão de `docs/design_system.md § "Campo de busca/autocomplete (seleção única)"`, o
mesmo componente que embasa H12). **Correção: reescrever CR5 na matriz com a descrição real (acima).
CR12, como proposta ("select estático ≥10 opções usa `data-tomselect`"), depende da mesma premissa
inválida. Decisão de Augusto (revisão deste documento): abandonar a regra — não formalizar CR12 em
nenhuma forma. Removida da matriz corrigida (§5) e do roteiro de prompts (§7.2).**

### 4.6 Regras propostas que já são doutrina explícita "sem verificador automático"

`docs/padroes_canonicos.md` já lista, com justificativa e desde antes desta análise, quatro regras
vinculantes que foram **deliberadamente** deixadas fora de `check_*_conformance.py` por serem
semânticas — não detectáveis por regex/AST simples:

| Regra do `padroes_canonicos.md` | Onde a matriz a reintroduz | Citação da doutrina existente |
|---|---|---|
| §1 — 404 vs 403 em rotas restritas por posse | Domínio 4, item avulso "§4.7 Posse" | *"não é verificada por `check_backend_conformance.py`: o padrão é semântico ... fica como regra vinculante de checklist/code review"* (`padroes_canonicos.md:24-27`) |
| §6 — async×sync de handlers | Domínio 6, regra `A1` | *"não existe verificador automático para ela ... regra de julgamento, não de sintaxe"* (`padroes_canonicos.md:120-121`) |
| §7 — verificação prévia de template WhatsApp | Domínio 7 (transversais), citado genericamente | *"regra é semântica ... não detectável por regex — fica como regra vinculante de checklist/code review"* (`padroes_canonicos.md:158-159`) |
| §9/§10 — separação de identidade / mapeamento de pontos de entrada de cache | Domínio 7 (transversais), citado genericamente | *"regra de julgamento semântico, não detectável por regex — não existe verificador automático para ela"* (`padroes_canonicos.md:174-175`, `padroes_canonicos.md:198`) |

**Isso não significa que a matriz esteja errada em querer reforçar essas regras — significa que
"formalizar como vinculante" não pode ser sinônimo de "escrever um verificador regex" para elas.**
A recomendação é manter a decisão de design já tomada (checklist/code review, não regex) para
§6/§7/§9/§10 e para §4.7. **Decisão de Augusto (revisão deste documento): manter `A1`/async×sync
como doutrina de julgamento — não revisitar, não automatizar.** O prompt 8 opcional cogitado em
§7.2 (heurístico não-bloqueante para A1) fica descartado; o roteiro passa a ter 7 prompts.

---

## 5. Matriz de Análise por Domínio — versão corrigida

A tabela abaixo substitui a matriz original. Convenções: **✅** = já vinculante hoje, sem ação;
**📄→✅** = documentada, precisa só de verificador novo; **🆕** = doc + verificador novos;
**🚫** = intencionalmente não automatizável (checklist/code review).

### 1. UI/CSS (`docs/design_system.md` → `check_ui_conformance.py`)

R1–R9 (✅), GF1 (✅, adicionar à matriz) — nenhuma mudança de comportamento, só documentação.
Novas, renumeradas sem o buraco de R14:

- **R10** 🆕 — nenhum `!important` sem justificativa comentada no CSS
- **R11** 🆕 — fontes/pesos via `--font-*` de `tokens.css` (nunca `font-size` cru em px)
- **R12** 🆕 — ícones apenas via classe `fa-*` (Font Awesome), sem unicode em `<i>`
- **R13** ✅ implementada (Prompt 6/7) — `check_r13`, **vinculante**: conjunto de ≥4 propriedades CSS
  idêntico entre 2+ arquivos `.css` (escopo `css/*.css` menos `tokens/pdf/offline.css`). 1 violação
  real corrigida (`.galeria-img` reusada pela thumb do filmstrip). Via `scripts/_dup_detect.py`
- **R14** ✅ implementada (Prompt 6/7) — `check_r14`, **aviso não-bloqueante**: mesmo conjunto de ≥4
  props em 2+ seletores distintos. 3 ocorrências conhecidas, não corrigidas (design). Introduziu o
  mecanismo `warnings`/`add_warning` em `check_ui_conformance.py`
- *(R10 "focus-visible" e R... "páginas standalone incluem tokens/components" da matriz original
  foram removidas por já serem R9/verificação manual documentada — ver design_system.md linha 1041)*

### 2. JavaScript (`docs/js_architecture.md` → `check_js_conformance.py`)

- **J1, J2** ✅ já implementada
- **J3** 📄→✅ — namespace `QiON.<Modulo>`, sem globais soltas — **precisa de verificador novo**
- **J4** 📄→✅ — alias global para handlers inline preservados — **precisa de verificador novo**
- **J5** ✅ decidido — permanece aviso não-bloqueante (decisão de Augusto); nenhuma ação de verificador
- **J6** 📄→✅ — idempotência HTMX (`htmx:afterSwap` sem duplicar listeners) — **precisa de verificador novo**
- **J7** 📄→✅ — PWA intacta (precache + versão de cache em `sw.js`) — **precisa de verificador novo**
- **J9** 🆕 — proibido `eval`/`innerHTML` com dado não sanitizado
- **J10** 🆕 — listeners em `htmx:afterSwap` usam `data-init`/`dataset.initialized`
- **J11** 🆕 — erros de rede/HTTP tratados com `QiON.toast(..., 'error')`
- **J12** 🆕 — busca por digitação com debounce ≥300ms via `QiON.utils.debounce`
- **J13** ✅ implementada (Prompt 6/7) — `check_j13`, **vinculante**: função nomeada (≥5 linhas,
  `def`/`corpo` normalizado) idêntica em 2+ `.js`. 1 violação real (`_setCookie`) → `QiON.UI.setCookie`
- **J14** ✅ implementada (Prompt 6/7) — `check_j14`, **vinculante**: string literal (url/erro-js/
  id-erro/msg) repetida em 2+ `.js` → `QiON.constants` (novo `modules/constants.js`). 11 grupos
  migrados. "Chaves de storage" sem achado (projeto não usa localStorage/sessionStorage)
- *(J8 removido — duplicata de H15, ver §4.4)*

### 3. HTML/Jinja2 (`docs/template_architecture.md` → `check_html_conformance.py`)

- **H1–H12** ✅ já implementada
- **L1–L4** ✅ já implementada — **incorporar à documentação e à matriz** (descrição em §3.3.1)
- **H14** ✅ implementada (Prompt 3/7) — nenhum comentário HTML com código desativado
- **H15** ✅ implementada (Prompt 3/7, **redefinida**) — `onclick`/`onchange` nunca carrega lógica de
  DOM inline (atribuição de propriedade, 2+ statements); chamada simples a função nomeada continua OK
  (sancionada por `J4`). O texto original "`data-*`, nunca `on*`" era incorreto — ver §4.4
- **H16** ✅ implementada (Prompt 3/7) — `hx-indicator` em `<button>`/`<form>`/`<select>` com
  `hx-post`/`hx-put`; **aviso não-bloqueante** (`check_h16`), pois `H11` já cobre a parte de
  segurança. **Onda 1 pós-roteiro:** os 44 pontos em 21 templates foram fechados com rótulo de
  texto contextual (`<span class="htmx-indicator text-xs text-muted">`), sem criar componente de
  spinner novo — `check_h16` agora acusa 0 avisos
- **H17** ✅ implementada (Prompt 3/7) — imagens de `/static/` também usam `?v={{ _sv }}` (extensão
  real de H10, `<img>` não coberto hoje)
- **H18** ✅ implementada (Prompt 6/7) — `check_h18`, **vinculante**: bloco de ≥10 linhas de HTML
  duplicado entre 2+ templates (janela deslizante de `scripts/_dup_detect.py`). 51 spans reais: 2
  100%-estáticos extraídos (`partials/modal_nova_pessoa.html`, `partials/paginacao_prev_next.html`);
  44 pares parametrizados reconhecidos na constante `H18_ACK` do verificador, cada um apontando
  H19/CR13/CR14. **Onda 5 (`prompt_onda5_backlog_h18ack_4pares_lote12`): 7 dos 44 extraídos** —
  bloco de período do dashboard → `partials/dashboard/bloco_periodo.html` (3 pares); cabeçalho
  WeasyPrint → `partials/pdf/cabecalho.html` (1 par); widget "profissional responsável" →
  `partials/profissional/busca_responsavel_campo.html` (3 pares). O par
  `identity/{setup,aceitar_convite}.html` teve a máscara CPF/telefone movida para `validation.js`
  mas **permanece em `H18_ACK`** (resíduo = exibição de erro de blur, mantida por página de
  propósito; shell de `<head>` compartilhado não extraído — exigiria H5/H9/R9 resolvendo
  `{% include %}`). **Onda 6 (`prompt_onda6_backlog_h19_filterbar_lote13`): 15 dos 37 removidos** —
  a clique de 6 templates do "Bloco A" do H19 migrada para a macro `ui.filter_bar(...)`.
  **Onda 7 (`prompt_onda7_backlog_h18ack_5familias_lote14`): 11 dos 22 removidos** — 6 famílias
  independentes fechadas via `{% include %}`/`{% call %}`: chat (`partials/mensageria/chat_painel_shell.html`),
  anexos/serviços + anexos-de-paciente (macro `ui.tabela_ou_vazio`), documentos lista
  (`partials/documentos/lista_celulas_comuns.html`), tabela de erros de importação
  (`partials/importacao/tabela_erros.html`), modal "Finalizar Atendimento" nos 4 templates de
  prontuário / 6 pares (`partials/prontuarios/modal_finalizar_atendimento.html`, com os 3 guards
  distintos — nenhum, `em_atendimento`, `agendamento.status == 'em_atendimento'` — mantidos fora
  do include). **Onda 8 (`prompt_onda8_backlog_h18ack_3clusters_lote15`): 7 dos 11 removidos** — os
  3 clusters restantes fechados via `{% include %}`/`{% call %}`: editor de "modelo"
  (`partials/campo_dados_variaveis_pj.html`, `partials/modelo_form_preambulo.html` +
  `partials/modelo_form_conteudo_acoes.html`, `partials/modelo_index_busca.html`), formulário de
  "categoria"/PJ (macro `ui.form_shell` + `partials/categoria_form_body.html` com
  `{% set _categoria_dominio %}`), e "Identificação Profissional" (macro
  `ui.profissional_identificacao`, com o campo de comissão editável-se-admin vs. sempre-disabled
  fora da macro). **4 pares permanecem**: 3 cross-domínio `pacientes`↔`pessoas` (decisão
  arquitetural) e `identity/{setup,aceitar_convite}` (bloqueado por H5/H9/R9).
  Cobre `CR13` (ver §4)
- **H19** 🟡 parcial — `.filter-bar` deve reutilizar macro canônico (`ui.filter_bar(...)`). **Onda 6
  (`prompt_onda6_backlog_h19_filterbar_lote13`)**: macro criada em `partials/_macros/ui.html`
  (parâmetros por instância: 1–2 campos de texto, par de datas com `dates_grouped` explícito, N chips
  `(valor, label)`, `clear` cru, `extra_hidden_fields`); **Bloco A** (6 templates da clique H18_ACK)
  migrado sem regressão funcional (só diffs cosméticos: ordem de `<input hidden>` e de atributos
  `name`/`id`). **Bloco B** (12 templates com `<select>`, 2º intervalo de data, paginação — lista na
  linha H19 da matriz §3.3) fora de escopo, candidato a Onda futura. Sem checker novo dedicado (H18
  já guarda a regressão do Bloco A; regra genérica falsaria no Bloco B) — ver §7.2
- *(H13 removido — absorvido por L1 generalizado, ver §4.2)*

### 4. CRUD/Lista gerenciável (`especificacao_crud_lista_gerenciavel.md` → `check_html_conformance.py`, CR*)

- **CR1–CR3** ✅ já implementada — **incorporar à documentação e à matriz** (hoje ausentes)
- **CR4, CR6, CR7, CR8** ✅ já implementada
- **CR5** ✅ já implementada — **descrição corrigida**: select dinâmico (loop Jinja) deve migrar para
  busca-por-digitação; `data-tomselect` **não** é escape hatch válido (ver §4.5)
- **CR9** ✅ implementada (Prompt 4/7) — `check_cr9`: `hx-target` obrigatório em todo `hx-get` de
  ação de lista (busca/filtro/paginação); exceção só para widgets de autocarregamento
  (`hx-trigger` `load`/`revealed`/`every`/`from:`)
- **CR10** ✅ implementada (Onda 2) — **sem verificador próprio**. Caminho genérico de toast
  (`X-Toast-*`) escolhido por Augusto, não `HX-Trigger: flashErro`. Mecanismo: `htmx.js` lê
  `X-Toast-Success`/`X-Toast-Warning`/`X-Toast-Error` independente do status (fallback pro corpo
  JSON `erro`/`detail` só em ≥400; `HX-Retarget` ainda suprime toast de erro no fluxo ≥400);
  `app/utils.py::aplicar_toast()` percent-encoda o texto (header não-ASCII quebra entre Starlette
  latin-1 e o cliente). `flashErro` eliminado do repositório. Auditoria dos 49 pontos de mutação
  no §9 (resumo agregado abaixo)
- *(CR12 abandonada — decisão de Augusto, ver §4.5; não formalizar em nenhuma forma)*
- **CR13** ✅ coberta por `H18` (Prompt 6/7) — **sem verificador próprio**. É um caso de H18
  filtrado por "ambos os arquivos no mesmo domínio de `app/templates/` + span contém `<tr`". Contra
  o repo real hoje: os pares `<tr>`-por-domínio ainda abertos em `H18_ACK` são os 3 cross-domínio
  `pacientes`↔`pessoas` (`{form,index}.html` + `partials/{pacientes,pessoas}/lista.html`); o par de
  importação `partials/importacao/{preview,resultado}.html` foi fechado na Onda 7
  (`partials/importacao/tabela_erros.html`). Ver `especificacao_crud_lista_gerenciavel.md § 12`
- **CR14** ✅ **implementada** (Onda 4 do backlog, `docs/archive/prompt_onda4_backlog_cr14_lote11.md`) —
  `check_cr14()` em `scripts/check_python_conformance.py` (mesmo arquivo de A3/A4). Reaproveita
  `_dup_detect.dedupe_blocks` sobre o **corpo** (sem a linha `def`/decorators) de handlers de rota
  de `app/routers/*.py`, `min_lines=4`; escopo restrito a `_is_route_handler()`, exclui
  `app/repositories/` e `app/whatsapp/`. Escape: `# noqa: CR14`. Compara só o corpo (≠ A3, que
  inclui a assinatura) porque nessa família o que varia por domínio é o **nome** do handler,
  enquanto o encanamento HTTP é copiado literalmente.
  - **Hipótese original descartada de novo**: não é sobre `_filtros_*` de repositório (0 duplicata),
    nem "boilerplate de parsing de query params" — a família real é a de **importação/analisar**.
  - **Família `post_importar_*_analisar`**: **7 handlers em 6 routers** (não "3 pares"):
    `calendario`/`servicos` (`post_importar_analisar`), `documentos`/`prontuarios`
    (`post_importar_modelos_analisar`), `financeiro` (`post_importar_categorias_analisar`) — os 5
    com corpo byte-idêntico chamando `svc_imp.validar_arquivo`/`analisar_para_preview` — mais
    `pops` com **dois** handlers (`post_importar_modelos_analisar` →
    `validar_arquivo_modelos`/`analisar_para_preview_modelos`; `post_importar_categorias_analisar`
    → `validar_arquivo_categorias`/`analisar_para_preview_categorias`). São **3 variantes de par de
    função de serviço** (genérica / `_modelos` / `_categorias`), não 2. Unificados atrás de
    `app/routers/_importacao.py::analisar_upload(arquivo, conn, validar_arquivo, analisar_para_preview)`
    — helper parametrizado por `Callable`, precedente `app/services/_importacao_utils.py`.
  - **`buscar_modelos`** (`GET /modelos/buscar`, JSON de autocomplete): byte-idêntico entre
    `documentos` e `prontuarios`. Extraído para `app/routers/_modelos.py::buscar_modelos_json`.
    `buscar_modelos_lista` (mencionado como "par idêntico" no prompt) **não** é idêntico —
    `documentos` calcula `tem_pj` e renderiza template próprio; não extraído.
  - **`pacientes.py::buscar` × `pessoas.py::buscar`**: gêmeos estruturais reais (mesma assinatura,
    mesmos `# noqa: BR3`), mas **não detectados** pelo checker (nome de repo/var/template diferem;
    maior run idêntico = 2 linhas) e **não extraídos** por decisão: um helper precisaria de 5
    parâmetros (contar/listar/template/chave-de-contexto/var) para dobrar ~7 linhas mecânicas, com
    ganho de LOC nulo e custo de indireção real; a mecânica compartilhada (`resolver_page_size` +
    `paginar`) já está em `app/utils.py`. Mesma doutrina de `H18_ACK` (não fundir pessoa×paciente
    sem decisão arquitetural).
  - **Cauda BR9 da Onda 2** (`if _aviso_periodo: aplicar_toast(...)`, 42 pontos/7 arquivos): **não
    é falso positivo** — como a comparação é do corpo inteiro do handler, a cauda só agruparia se
    dois handlers fossem idênticos por completo (aí duplicação CR14 real). Nenhum filtro especial
    necessário; guardado por teste (`test_check_python_conformance_cr14.py`).
  - Checker verde após as extrações: `A3/A4/CR14 -- OK  0`.
- *(CR11 removido daqui — vira BR12, ver §4.3)*
- **§4.3, §4.5, §4.6/BR3, §7.4, §8, §8.1** — confirmadas contra `especificacao_crud_lista_gerenciavel.md`
  (seções existem exatamente como citado); **§8/§8.1 já têm cobertura parcial via L2/L4**, atualizar
  a nota da matriz para refletir isso em vez de tratá-las como 100% não verificadas
- **§4.7 Posse** 🚫 — mantido como checklist/code review (duplicata de `padroes_canonicos.md § 1`, ver §4.6) — **não** vira regra `CR*`/`BR*`

### 5. Backend/Repositórios (`especificacao_crud_lista_gerenciavel.md` → `check_backend_conformance.py`, BR*)

- **BR1–BR4** ✅ já implementada
- **BR5** ✅ implementada (Prompt 5/7) — `check_br5`, **vinculante**: mutação de negócio
  (`conn.commit()`) num service que já usa `auditoria.registrar(` também audita no mesmo bloco.
  5 gaps reais corrigidos (4 chamadas de auditoria novas + `# noqa: BR5` em `identity.autenticar`).
  **Onda 1 pós-roteiro:** `BR5_DEF_RE` passou a casar `^(?:async )?def \w` — `async def` de nível
  de módulo agora abre bloco próprio; único ponto exposto (`mensageria.criar`) recebeu
  `auditoria.registrar` espelhando `criar_envio_documento`
- **BR6** ✅ implementada (Prompt 5/7) + **backlog fechado (Onda 3)** — `check_br6`, **aviso
  não-bloqueante** (não vinculante): `except ValueError` de `try:` que chama service sem
  `status_code=`/`raise HTTPException` no corpo do próprio `except`. A reformulação original
  ("→ `HTTPException` 422/409") não batia com o padrão idiomático real (respostas HTMX usam
  `status_code=` em `TemplateResponse`, não `raise`); o alvo foi redefinido. Os 18 pontos foram
  triados em 3 categorias e zerados na Onda 3 (12 toggles + 2 mensageria com `# noqa: BR6`
  justificado; 4 forms HTML puros passaram a sinalizar erro por `?erro=` no redirect 303).
  `check_backend_conformance.py`: **BR6 de 18 → 0**. Detalhe em §9.5
- **BR7** ✅ resolvida (Prompt 5/7) — verificado: 100% coberta pelo escopo atual de BR4, **sem
  verificador próprio**. Investigação em §9.4
- **BR8** ✅ implementada (Prompt 5/7) — `check_br8`, **vinculante**: `except sqlite3.IntegrityError`
  com corpo literalmente `pass` em `app/services/` ou `app/repositories/`. Verificador preventivo —
  0 ocorrências reais hoje (convenção já seguida)
- **BR9** ✅ implementada (Prompt 5/7) + **backlog fechado (Onda 2)** — `check_br9`, **aviso
  não-bloqueante**: função de router com `data_inicio: str`/`data_fim: str` (exceto prefixo `ret_`)
  sem `fromisoformat` **nem `sanitizar_periodo(`** no corpo. Decisão de Augusto: **ignorar o filtro
  malformado + avisar por `X-Toast-Warning`** (nunca 422, nunca silêncio). Helper canônico
  `app/utils.py::sanitizar_periodo(data_inicio, data_fim) -> (inicio, fim, aviso)`. Os 42 pontos
  (7 arquivos: agendamentos, atendimento, documentos, financeiro, identity_usuarios, mensageria,
  pacientes) foram fechados: `check_br9` volta a **0 avisos**
- **BR10** ✅ implementada (Prompt 6/7) — `check_br10`, **vinculante**: função de nível de módulo
  (≥4 linhas) idêntica em 2+ arquivos de `app/services/*.py` raiz. 2 violações reais →
  `app/services/_texto_utils.py` (`normalizar_conteudo`/`conteudo_tem_texto`) e
  `app/services/_importacao_utils.py` (`buscar_existentes_por_titulo`, repo-fn parametrizada)
- **BR11** ✅ implementada (Prompt 6/7) — `check_br11`, **vinculante**, escopo estrito cross-file:
  string SQL (≥40 chars, texto-fonte normalizado) em `.execute()` idêntica entre 2+ arquivos de
  `app/repositories/*.py`. 2 violações reais → `app/repositories/_categorias.py` (helper com
  SELECT-prefix parametrizado, usado por financeiro/pops). Duplicação intra-arquivo documentada, não
  tratada como violação (ex.: `atendimento.py` `UNION ALL ... ORDER BY data_referencia DESC, id DESC`)
- **BR12** ✅ implementada (Prompt 5/7) — `check_br12`, **vinculante**: `ORDER BY <coluna única>
  ... LIMIT ? OFFSET ?` em `app/repositories/` sem 2ª coluna de desempate. 29 violações reais
  corrigidas (`<alias>.id DESC`). Limitação documentada: `ORDER BY` via variável interpolada
  (`calendario.py._ORDER`) não é resolvido. Ex-CR11 (domínio errado), ver §4.3
- **§6.1, §6.2, §6.3, §1 (Router→Service→Repository)** 🚫 — arquiteturais/estruturais, mantidas como
  code review, não regex

### 6. Python (lint) (`pyproject.toml` → `check_python_conformance.py`)

- **E/W/F/I/UP/B** ✅ já implementada via ruff — nenhuma ação
- **A1** 🚫 — decidido: mantida como doutrina de julgamento (`padroes_canonicos.md § 6`); não
  automatizar (decisão de Augusto, ver §4.6). Nenhuma ação de verificador
- **A2** 🆕 (caminho barato) — ativar `TID252` no ruff em vez de código Python custom
- **A3, A4** ✅ implementadas (Prompt 6/7) — `check_a3`/`check_a4` em `check_python_conformance.py`
  (que deixou de ser wrapper puro de `ruff`: `ruff check .` + checks custom; exit 1 se qualquer um
  falhar). Generalização aprovada de BR10/BR11 — texto original não recuperado, ver
  `padroes_canonicos.md § 12`. A3: 1 violação real (`_qs_retorno_categorias` routers financeiro/pops
  → `app/routers/_lista_retorno.py`). A4: 6 violações (4 `loader_*.py` de `implantacao/` +
  `dependencies.py`/`jinja_filters.py`) resolvidas chamando a função de repositório existente
  (+ nova `identity.buscar_papel_por_id`, mínima). Exclusões documentadas: `app/whatsapp/`
  (submódulo à parte), handlers de rota decorados (escopo de CR14)

### 7. PDF/Papelaria (`docs/papelaria_documentos.md` → `check_pdf_conformance.py`) — domínio ausente da matriz original

- **PDF1, PDF2** ✅ já implementada — incorporar à matriz como 7º domínio, sem ação de código

### 8. Regras transversais (aplicáveis conforme contexto)

Mantido, com a ressalva do §4.6: §6, §7, §9, §10 de `padroes_canonicos.md` são **doutrina
deliberadamente não-automatizada** — este item da matriz deve dizer isso explicitamente (motivo,
não só "verificar quando cabível"), para que uma sessão futura não tente "corrigir a lacuna"
escrevendo regex para julgamento semântico.

---

## 6. Ciclo de aprendizado coevolutivo — revisão

**Achado central:** o ciclo de 3 fases da matriz **não é um processo novo**. Em 2026-08-18, Augusto
declarou (memória `qion-claude-code-prompt-model.md`, seção "Adendo 2026-08-18"):

> *"O aprendizado coevolutivo contínuo — aplicado a cada geração, execução e revisão de diff de
> prompts — é o padrão canônico supremo do projeto ... governa todos os demais itens."*

Esse padrão já tem contraparte operacional em dois lugares:

1. **Lado Cowork** (esta memória): ao investigar para gerar um prompt, perguntar "essa investigação
   revelou memória/padrão desatualizado?" (eixo 2026-08-10) **e** "esse mesmo formato de defeito pode
   existir em outro módulo, mesmo sem eu ter tocado nele?" (eixo novo, 2026-08-18).
2. **Lado Claude Code** (`CLAUDE.md:100-108`, bullet "Sinalização coevolutiva"): reportar no relatório
   final da execução qualquer divergência entre memória/padrão documentado e o que foi encontrado, e
   qualquer padrão de defeito similar visto em outro módulo — mesmo fora do escopo do lote.

O ciclo de 3 fases da matriz é, na prática, a **operacionalização desse mesmo princípio**,
especializada para o caso concreto de "violação de `check_*_conformance.py` encontrada numa
auditoria". Ele não conflita com a doutrina existente — mas hoje os dois textos não se
referenciam, o que cria risco real de leitura como dois processos paralelos (e de divergirem com o
tempo). Ele também contribui duas coisas genuinamente novas que a doutrina supremo ainda não tinha:
um **template estruturado de entrada de memória** (título/Contexto/Regra canônica/Sintoma/
Correção/Data) e uma **tabela de reincidência** formal (módulo/arquivo/regra/status/ação) para a
Fase 3.

### 6.1 Correção necessária: qual "MEMORY.md"?

A Fase 2 da matriz diz "registrar novo tópico ... em `MEMORY.md`" sem especificar **qual** dos dois
sistemas de memória independentes do projeto (Cowork: ~42 arquivos `qion-*.md` locais; Claude Code:
memória própria em `.claude/projects/.../memory/`, ver memória `qion-projeto-correcao-memoria.md`).
Como o ciclo de 3 fases roda **durante a execução do Claude Code** (é ele quem corrige a violação),
"MEMORY.md" na Fase 2 deve ser a **memória do próprio Claude Code**; a ponte para a memória da
Cowork já existe e é o mecanismo comprovado de "Sinalização coevolutiva" no relatório final —
**não é preciso inventar um caminho novo**, só deixar explícito que a Fase 2 escreve local (Claude
Code) e o relatório final é o que propaga para a Cowork revisar e, se aplicável, gravar na sua
própria memória.

### 6.2 Texto proposto para incorporar ao padrão canônico

> **Procedimento de correção de violação de conformidade (3 fases)** — aplicação operacional, para
> violações de `check_*_conformance.py`, do padrão canônico supremo de aprendizado coevolutivo
> contínuo (ver `CLAUDE.md` § Sinalização coevolutiva e memória Cowork
> `qion-claude-code-prompt-model.md`, Adendo 2026-08-18). *(seguido do texto das Fases 1–3 da matriz,
> com a correção de 6.1 aplicada à Fase 2)*

Essa é uma adição a `docs/padroes_canonicos.md` (não um documento novo) — ver roteiro de prompts em
§7.2.

---

## 7. Plano de ação

### 7.1 O que a Cowork faz diretamente, agora (sem passar pelo Claude Code)

A memória e os padrões que vivem **só do lado Cowork** (não são arquivos do repositório Git) são
atualizados diretamente nesta sessão:

- Registrar em memória Cowork (novo tópico, ligado a `[[qion-overview]]` e
  `[[qion-claude-code-prompt-model]]`) o inventário formalizado de regras (lacunas, sobreposições,
  correções) deste documento, para que sessões futuras da Cowork não precisem re-derivar esta análise.
- **Não é possível** "atualizar a memória do Claude Code" diretamente — ela vive na máquina/perfil
  do Claude Code e só é escrita por ele mesmo durante execuções (ver `qion-projeto-correcao-memoria.md`,
  princípio "semente estática nunca é alvo de escrita automática" — o mesmo vale para a memória viva
  do Claude Code a partir de outra ferramenta).

### 7.2 O que precisa ir para o Claude Code (arquivos do repositório: `docs/*.md`, `scripts/check_*.py`, `CLAUDE.md`, `pyproject.toml`, testes)

Qualquer mudança em `docs/*.md` **e** `scripts/check_*_conformance.py` tem que acontecer no mesmo
commit (`docs/padroes_canonicos.md § 5`: *"Mudança de padrão = mudar o `.md` e o verificador, no
mesmo commit"*), com `pytest` verde e `check_conformance.py` saída 0 ao final de cada lote
(`CLAUDE.md`, regra de ouro). Isso só é possível de forma segura e revisável através do Claude Code,
seguindo o modelo canônico já estabelecido (memória `qion-claude-code-prompt-model.md`) — nunca
escrevendo código de produção diretamente nesta sessão.

Dado o volume (≈30 regras novas entre 7 domínios, mais 1 rewiring de hook, mais a revisão do
ciclo), a recomendação é **não gerar um prompt único "implemente tudo"** — o próprio histórico do
projeto mostra prompts grandes demais gerando lotes difíceis de revisar por diff (ver lição
"CR6/§4.3" em memória: escala real só aparece investigando). Roteiro sugerido, em lotes pequenos e
sequenciáveis, cada um sua própria revisão de diff:

| # | Prompt | Escopo | Risco de implementação |
|---|---|---|---|
| 1 | **Correção da matriz-fonte + reconciliação do ciclo coevolutivo** | Só documentação: corrigir `docs/padroes_canonicos.md` (adicionar procedimento de 3 fases reconciliado, §6.2), `docs/design_system.md` (R10-R14 renumeradas), `docs/js_architecture.md` (documentar J8-J14 removendo J8), `docs/template_architecture.md` (documentar L1-L4, H14-H19 sem H13), `especificacao_crud_lista_gerenciavel.md` (documentar CR1-CR3, corrigir CR5, mover CR11→BR12). **Sem mudança de verificador ainda.** | Baixo — só prosa, alto valor imediato (fecha a divergência doc↔código já existente) |
| 2 | **JS: fechar a lacuna J3/J4/J6/J7** (as já-"documentadas-mas-não-verificadas`) | Novo verificador para as 4 regras mais urgentes — são as que `js_architecture.md` já afirma estarem ativas | Médio — J6 (idempotência) e J4 (alias) exigem heurística sobre padrão de código real, testar antes do prompt (padrão já usado em CR6/H12) |
| 3 | **HTML: H14, H15 (redefinida), H17 — bloqueantes; H16 — aviso; H19 removida do roteiro, ver nota** (exclui H18) | H14/H15/H17 regexáveis; H16 vira aviso não-bloqueante (H11 já cobre a segurança); H19 **não** era regexável (macro nova + migração de ~18 templates — precisa de prompt próprio) | Baixo–médio (✅ fechado) |
| 4 | **CRUD: só CR9** (CR10 → pendência de decisão; CR13/CR14 → Prompt 6) | Só CR9 era regexável direta. A investigação do Prompt 4/7 encontrou que CR10 não tem lastro no código atual (`X-Toast-*` lido em `htmx.js` sem produtor no backend — decisão de produto pendente, ver §9) e que CR13/CR14 são comparação entre arquivos (cluster do detector de duplicação, Prompt 6) | Baixo (só CR9, ✅ fechado) |
| 5 | **Backend: BR5, BR6, BR8, BR9, BR12** (BR7 só depois de confirmar se já está coberta) | Regexáveis, BR12 reaproveita o layout de BR1/BR2 | Médio |
| 6 | **Detector de duplicação compartilhado** (ver §7.3) — alimenta R13/R14, J13/J14, H18, BR10/BR11, A3/A4 (+ CR13 coberta) | Infra nova (`scripts/_dup_detect.py`) reutilizada por 5 verificadores | **✅ fechado (Prompt 6/7)** — `_dup_detect.py` (`dedupe_blocks` + `find_sliding_window_duplicates`), 10 regras + CR13. CR14 confirmada fora do roteiro (par de H19). Achados coevolutivos no §7.3 |
| 7 | **Python: A2 via ruff (TID252)** | Config `pyproject.toml` (`select` + `flake8-tidy-imports.ban-relative-imports`) + 1 teste. Rewiring do hook citado aqui originalmente **já fechou cedo no Prompt 5/7** — ver §7.4 | **✅ fechado (Prompt 7/7)** — `TID` no `select`, `ban-relative-imports = "all"`; `ruff check .` com 0 violações reais (regra é 100% preventiva). Nenhum arquivo de `app/` tocado |
| — | *(prompt 8 descartado — Augusto confirmou manter `A1` como doutrina de julgamento, não automatizar; ver §4.6)* | — | — |
| — | J5 (mantém aviso) e CR12 (abandonada) | **Decididos por Augusto na revisão deste documento — ver §9** | — |

> **Roteiro de 7 prompts CONCLUÍDO (Prompt 7/7, 2026-08).** Todas as 7 linhas da tabela acima
> têm status final: Prompt 1 (docs), 2 (JS J3/J4/J6/J7), 3 (HTML H14/H15/H17), 4 (CRUD CR9),
> 5 (Backend BR5/BR6/BR8/BR9/BR12 + rewiring do hook §7.4), 6 (detector de duplicação —
> R13/R14, J13/J14, H18, BR10/BR11, A3/A4, CR13), 7 (Python A2 via TID252). O prompt 8 opcional
> foi descartado (§4.6). Regras deixadas fora do roteiro por exigirem prompt próprio: H19/CR14
> (macro `ui.filter_bar` + migração de ~18 templates), CR10 (`X-Toast-*` — decisão de produto
> pendente, §9).

Cada prompt segue o modelo já validado (`qion-claude-code-prompt-model.md`): investigar e, para
qualquer heurística nova e não-trivial, **testar a implementação real via `device_bash` contra o
repositório** antes de entregar como prompt pronto (não como sugestão a refinar) — disciplina já
comprovada nos achados CR6 e H12 do projeto.

### 7.3 Recomendação arquitetural: um detector de duplicação, não seis — ✅ FECHADO (Prompt 6/7)

Seis regras da matriz corrigida (R13/R14, J13/J14, H18, BR10/BR11, A3/A4, CR14) são todas variações
do mesmo problema: "o mesmo bloco/função/query aparece 2+ vezes". Implementar seis heurísticas
bespoke, uma por domínio, multiplica risco de inconsistência e manutenção. **Recomendação: extrair
um utilitário compartilhado** (ex.: `scripts/_dup_detect.py`) — implementada no Prompt 6/7.

`scripts/_dup_detect.py` expõe duas primitivas **agnósticas a `noqa` e sem parsing de linguagem**
(cada `check_*` extrai seus blocos e filtra `noqa` antes de reportar):

- `dedupe_blocks(blocks, min_lines)` — agrupa `Block`s cujo corpo normalizado (linhas não-vazias,
  whitespace colapsado) é idêntico e presente em 2+ arquivos distintos. Usado por R13/R14 (regra
  CSS), J13 (função JS), J14 (literal), BR10/A3 (função Python via `ast`), BR11/A4 (literal SQL).
- `find_sliding_window_duplicates(files, min_lines=10)` — spans maximais de linhas consecutivas
  idênticas entre pares de arquivos distintos, mesclados (sem as N−k+1 janelas deslizantes),
  ignorando janelas majoritariamente em branco. Usado por H18.

Limiar de linhas por regra (resolvida a inconsistência ">5 vs ≥10" da matriz): R13/R14 ≥4
propriedades; J13/BR10/A3 ≥4 linhas não-vazias (o `def` conta — o texto do Diagnóstico do Prompt 6
dizia "≥5", mas as funções-alvo reais têm 4-5 linhas totais e a trivial `_conteudo_tem_texto` tem 2,
então ≥4 é o corte que isola duplicação real sem a glue de 2 linhas); J14 sem limiar de linha (1
literal); BR11/A4 ≥40 caracteres normalizados (exclui `SELECT ... WHERE id = ?` trivial); H18 ≥10
linhas.

#### Achados coevolutivos do Prompt 6/7 (registrados, não corrigidos aqui)

1. **`COMPONENT_CSS` de `check_ui_conformance.py` tinha lacuna de escopo pré-existente:** a lista
   fixa de 10 arquivos usada por R1–R9 **excluía** `auth.css`, `dashboard.css`, `importacao.css` e
   `sidebar.css`. **Resolvido na Onda 1 pós-roteiro:** os 4 entraram em `COMPONENT_CSS`; R1 (3 hex
   + 1 rgb reais) corrigido com tokens novos (`--color-skeleton-*`, `--color-result-*`,
   `var(--shadow-dropdown)`); R2 (~55 `rem`/`px` crus) entra como aviso não-bloqueante `R2-onda1`
   via `COMPONENT_CSS_R2_WARN_ONLY`, pendente de prompt de limpeza com QA visual tela a tela.
2. **A3/A4 acham mais duplicação do que o Diagnóstico do Prompt 6 previa.** A3: além de
   `_qs_retorno_categorias` (corrigida), havia handlers de rota duplicados entre routers — material
   de **CR14**, por isso `check_a3` exclui handlers decorados. **Fechado na Onda 4 do backlog**
   (`check_cr14()` + helpers `app/routers/_importacao.py` / `_modelos.py`): a família real é a de
   importação/analisar (7 handlers/6 routers, não "4 pares") + `buscar_modelos`. Detalhe completo
   em §9. Também: `_fmt_data_hora_atendimento` idêntica em `services/atendimento.py` e
   `whatsapp/scheduler.py` (whatsapp é submódulo à parte, excluído de A3; candidato a extrair p/
   util compartilhado). A4: o Diagnóstico dizia "todas em `loader_*.py`", mas 2 dos 6 pares reais
   envolvem `app/dependencies.py`/`app/jinja_filters.py` reimplementando query de `identity.py` —
   corrigidos no Prompt 6/7 (o Diagnóstico assumia que `dependencies.py` "não duplica nada").
3. **`H18` acha 51 spans, não ~2.** 2 extraídos; 44 pares de duplicação **parametrizada** entram na
   constante `H18_ACK` do verificador (idioma `L2_EXEMPT`/`WEASYPRINT_DOCS`), não em 44 comentários
   `{# noqa: H18 #}` inline — peppering 40 templates de produção é a "cirurgia de template
   arriscada" que o guardrail do próprio prompt manda evitar. **Onda 5 extraiu 7 (→ 37 restantes);
   Onda 6 removeu 15 do H19/filter-bar (→ 22 restantes); Onda 7 removeu 11 de 6 famílias
   independentes (→ 11 restantes); Onda 8 removeu os 7 pares dos 3 clusters restantes (→ 4
   restantes: 3 cross-domínio `pacientes`↔`pessoas` + `identity/{setup,aceitar_convite}`)**, ver
   `prompt_onda5_backlog_h18ack_4pares_lote12`, `prompt_onda6_backlog_h19_filterbar_lote13`,
   `prompt_onda7_backlog_h18ack_5familias_lote14`, `prompt_onda8_backlog_h18ack_3clusters_lote15`
   e o item
   H18 do §3. `H18_ACK` agrupa por regra futura
   (H19 `.filter-bar`; CR13 `<tr>` por domínio; CR14 corpo de handler entre routers) + candidatos genuinamente
   estáticos a extrair num prompt de limpeza (blocos de período do dashboard; cabeçalho WeasyPrint
   `documentos/pops` pdf; shell auth `setup`/`aceitar_convite`).
4. **`check_html_conformance.py` não reconfigurava stdout p/ UTF-8** — o run standalone quebrava em
   terminal cp1252 (rótulo de `L4` tem `←`). Corrigido no Prompt 6/7 (mesmo guard de
   `check_js_conformance.py`).
5. **`CLAUDE.md` descreve `check_python_conformance.py` como "wrapper de `ruff check .`"** — desde o
   Prompt 6/7 é wrapper + checks custom A3/A4. Atualizar a linha de `CLAUDE.md` (fora do escopo do
   Prompt 6/7, que não toca `CLAUDE.md`).

### 7.4 Rewiring necessário do hook de enforcement — ✅ resolvido (Prompt 5/7)

`scripts/claude_conformance_hook.py` só disparava o domínio `backend` para edições de `.py` **dentro
de `app/repositories/`** — não para `app/services/` nem `app/routers/`. As novas regras BR5/BR6/BR8/
BR9 tocam justamente `services/`/`routers/`. **Corrigido no Prompt 5/7** (Lote 1): a condição de
roteamento agora é
`any(p in rel for p in ("app/repositories/", "app/services/", "app/routers/"))`, e o docstring do
módulo reflete as três pastas. Testado manualmente com evento `PostToolUse` simulado para
`app/services/pessoas.py` → domínio resolvido inclui `backend`.

---

## 8. Resposta à Dúvida 5 — método recomendado: **(d), combinando os três**

Nenhuma opção isolada serve para o conjunto inteiro de tarefas pedidas — cada uma tem uma classe de
mudança diferente:

- **(c) Diretamente pela Cowork, sem prompt:** correto **só** para o que é memória/estado exclusivo
  da Cowork (§7.1) — não existe "atalho" mais seguro que isso, e forçar isso para o Claude Code seria
  desnecessário (não é código nem arquivo do repositório).
- **(b) Prompts para o Claude Code:** correto para **tudo que é arquivo do repositório**
  (`docs/*.md`, `scripts/check_*.py`, `CLAUDE.md`, `pyproject.toml`, testes) — é o único caminho que
  respeita a regra já vinculante "mudar padrão = mudar `.md` **e** verificador no mesmo commit, com
  `pytest` verde e diff revisável" (§7.2). Escrever esse código diretamente nesta sessão, sem
  Claude Code, contornaria o processo de commit-por-lote/hooks/pre-commit que é a própria "camada de
  enforcement" que se está tentando reforçar — seria inconsistente com o objetivo da tarefa.
- **(a) Prompts para a própria Cowork:** não se aplica aqui — não há uma segunda instância de Cowork
  a ser instruída; a Cowork já está executando a análise diretamente.
- **(e) Outro método:** não identificado nenhum melhor que a combinação acima.

**Portanto: (d).** Este documento em si é o produto do item (c) desta rodada (memória/análise
Cowork); o roteiro de 7 prompts em §7.2 é o produto do item (b), a ser gerado prompt-a-prompt (não
todos de uma vez) conforme cada lote anterior fecha com diff revisado — mesmo padrão que já
funcionou nas últimas ~10 execuções documentadas na memória do projeto.

---

## 9. Decisões de Augusto

Decididas na revisão deste documento:

1. **J5** (código morto): **mantém como aviso não-bloqueante.** Nenhuma ação de verificador — check D
   de `check_js_conformance.py` permanece como está. Prompt 2 cobre só J3/J4/J6/J7.
2. **CR12** (`<select>` estático ≥10 opções): **abandonada.** A escrita original da matriz dependia
   de uma premissa inválida (§4.5 — TomSelect nunca vendorizado) e não será reformulada em nenhuma
   forma. Removida da matriz corrigida (§5) e do roteiro de prompts (§7.2).
3. **A1** (async×sync): **mantém como doutrina de julgamento** (`padroes_canonicos.md § 6`) — não
   automatizar. O prompt 8 opcional (heurístico não-bloqueante) fica descartado; o roteiro passa a
   ter **7 prompts**.

Pendente (não bloqueia o início do prompt 1):

4. **BR7**: ✅ **resolvida (Prompt 5/7).** A investigação confirmou que o escopo atual de BR4 já
   cobre 100% dos uploads de sistema — nenhum verificador novo. Detalhe em §9.4.
5. **CR10** (feedback pós-mutação / toast): ✅ **resolvida na Onda 2.** Augusto decidiu o caminho
   genérico de toast (`X-Toast-*`), não `HX-Trigger: flashErro`. Entregue: (a) listener de
   `htmx.js` reescrito — lê `X-Toast-Success`/`X-Toast-Warning`/`X-Toast-Error` independente do
   status, mantendo fallback pro corpo JSON (`erro`/`detail`) em ≥400 e a supressão por
   `HX-Retarget`; (b) `app/utils.py::aplicar_toast(response, *, sucesso/aviso/erro)` — percent-encoda
   o texto (`quote`), decodificado no cliente com `decodeURIComponent`, porque header não-ASCII
   quebra entre Starlette (latin-1) e o cliente; (c) `flashErro` eliminado (3 emissores migrados
   para `X-Toast-Error`, listener + `#flash-servicos` removidos de `servicos/index.html`).
   **Auditoria dos 49 `hx-post/put/delete` em 24 templates** (categorias do Lote 3):
   - **8 pontos `HX-Retarget`** (`atendimento` servicos incluir/editar + anexos upload/remover,
     `mensageria` chat responder/nova-mensagem, `pacientes` anexos upload) — feedback inline por
     swap, **intocados** (guardrail).
   - **Categoria A (feedback visível por swap, não tocado):** toggles de status que trocam o
     badge/rótulo da linha (`servicos`, `calendario`, `documentos`/`prontuarios` modelos,
     `financeiro` categorias/operadoras, `pops`, `pops` categorias, `pessoas-juridicas`,
     `identity` usuarios), fluxos com `HX-Redirect` (`atendimento` status/converter/remarcar,
     `financeiro` recebimento-particular, `documentos` finalizar/remover/reabrir/cancelar),
     re-render de partial com estado novo (`pacientes` responsáveis, `pessoas` opt-in/opt-out,
     `atendimento` opt-in-conceder no caminho feliz, `mensageria` templates/finalidade).
   - **Categoria C (erro já em JSON `erro`/`detail` ≥400):** coberta pelo fallback do listener do
     Lote 1 — sem mudança de código (`atendimento` status/converter/remarcar/recebimento,
     `documentos` finalizar/…, toggles com `JSONResponse({"erro":"nao_encontrado"}, 404)`).
   - **Categoria B (sucesso sem sinal):** `whatsapp/templates/sincronizar` (`hx-swap="none"`) →
     `X-Toast-Success` com a contagem sincronizada.
   - **Categoria D (erro engolido/sem corpo estruturado):** `financeiro` categorias/operadoras +
     `pops` modelos/categorias + `pessoas-juridicas` toggle (`except ValueError: pass` →
     `X-Toast-Error` com a mensagem do serviço), `atendimento` opt-in-conceder (404/422 texto puro),
     `pacientes` `add_responsavel`/`set_principal_responsavel` (422 com `erro` de contexto que o
     HTMX 1.9 **não swapa** sem `HX-Retarget` — ver achado coevolutivo abaixo) e `editar-data` de
     anexo. Já resolvidos na Onda 1 os pares `identity` usuarios e `servicos/toggle-agendamento`
     (Lote 2).

   > **Achado coevolutivo (registrado, correção fora do escopo deste prompt):** o padrão
   > `TemplateResponse(partial, {"erro": ...}, status_code=422)` **sem `HX-Retarget`** é uma
   > não-feedback silenciosa sob o `htmx:beforeSwap` atual de `htmx.js` (que só força swap de 4xx
   > quando há `HX-Retarget`). Aparece em `pacientes` (responsáveis) e provavelmente em outros
   > routers que devolvem 422 com `erro` de contexto esperando um swap que não acontece. Candidato a
   > prompt futuro: ou padronizar `X-Toast-Error` nesses pontos, ou habilitar swap de 422 no
   > `beforeSwap`.

Nenhuma pendência restante bloqueia o início do prompt 1 (correção só de documentação), que pode
começar imediatamente após aprovação deste documento.

### 9.4 BR7 — investigação (Prompt 5/7): já 100% coberta por BR4

Pergunta: "uploads de sistema (assinatura, logomarca, editor de imagens) também gravam via
`pasta_quion()` e não sob `app/static/`, ou seja, BR7 já está coberta pelo escopo atual de BR4?"

**Conclusão: sim, sem verificador BR7 novo.** Evidência (repositório real, 2026-08-27):

- Todo o código de gravação de upload de sistema vive em `app/services/*.py` — o mesmo glob que
  `check_br4()` já varre (`SERVICES_DIR.glob("*.py")`): `editor_imagens.py:23`
  (`pasta_quion() / "uploads_editor"`), `pdf_utils.py:47,49` (`pasta_quion() / "uploads_perfil" /
  "assinaturas"|"logomarcas"`), `pessoas_juridicas.py:13` (`pasta_quion() / "uploads_perfil" /
  "logomarcas"`), `profissional.py:12` (`pasta_quion() / "uploads_perfil" / "assinaturas"`). Todos
  já usam `pasta_quion()` corretamente, nunca `app/static/...uploads`.
- Busca exaustiva por operação de escrita de arquivo (`open(`, `.write(`, `.write_bytes`,
  `.write_text`, `shutil.copy`, `shutil.move`) em `app/routers/*.py` e `app/utils.py` — **zero
  ocorrências**. Não existe código de gravação de upload fora de `app/services/`, então não há
  ponto cego que BR4 deixe passar.
- A única ocorrência de `"static"` em `.py` fora de `app/services/` é o mount padrão do FastAPI
  (`app/main.py:147` — `app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), ...)`) e a
  allowlist de prefixos de `src` em `app/jinja_filters.py:83` — nenhum é gravação de upload.

Ação: apenas a nota de escopo em `especificacao_crud_lista_gerenciavel.md § 6.4`. `§ 5` (Backend)
marca BR7 como ✅ resolvida.

### 9.5 BR6 — backlog fechado (Onda 3): rotas que capturam `ValueError` de service sem status de erro

`check_br6()` (aviso não-bloqueante, implementado no Prompt 5/7) sinaliza todo bloco
`except ... ValueError ...:` de um `try:` que chama `svc*.`/`service*.` cujo corpo não define
`status_code=` nem `raise HTTPException` — o checker só olha status HTTP, não distingue "sem sinal
nenhum" de "sem status mas com toast/swap inline". A Onda 2 (CR10/BR9) já cobrira o feedback ao
usuário em quase todos os pontos; a Onda 3 fez a triagem final e **zerou o aviso**.

Estado inicial da Onda 3 (`python scripts/check_backend_conformance.py`): **18 avisos, 5 arquivos**
— mesma lista do Prompt 5/7. O item #10 do backlog ("`except ValueError: pass` isolado", 14
ocorrências / 4 arquivos na contagem publicada) já tinha caído para **4** como efeito colateral da
Onda 2 (os pontos da categoria D dela trocaram `pass` por `erro = str(e)` + `aplicar_toast`).

Os 18 avisos foram divididos em 3 categorias reais e tratados assim:

| Categoria | Pontos | Tratamento na Onda 3 |
|---|---|---|
| **T — toggle com re-render de linha** | 12 (`financeiro` operadoras/categorias `ativar`/`desativar`; `identity_usuarios` `ativar`/`desativar`; `pessoas_juridicas` `ativar`/`desativar`; `pops` modelos/categorias `inativar`/`reativar`) | `# noqa: BR6` literal em cada `except`, com comentário. Padrão já correto e documentado (`especificacao_crud_lista_gerenciavel.md` §§ 4.4/9/11, também atualizadas): re-render de `linha.html` + `aplicar_toast(erro=str(e))`, resposta `200`. Nenhuma mudança funcional |
| **S — erro renderizado inline no swap** | 2 (`mensageria.py` `chat_responder`, `chat_nova_mensagem_post`) | `chat_responder`: `# noqa: BR6` — erro via `hx-swap-oob` em `#chat-responder-erro` (div fixo acima do form), sempre visível. `chat_nova_mensagem_post`: **fix real** — o `except` re-renderizava o modal usando o `hx-target="#chat-painel"` do form (usado só no sucesso), caindo atrás do overlay ainda aberto; passou a enviar `HX-Retarget=#modal-nova-mensagem-corpo` + `HX-Reswap`, e `chat-nova-mensagem.js` só fecha o modal quando o retarget é `#chat-painel`. `# noqa: BR6` após o fix |
| **G — falha real e silenciosa em form HTML puro** | 4 (`financeiro.py` `comissoes_pagar`; `identity_usuarios.py` `post_revogar_convite`; `pessoas_juridicas.py` `post_vincular`, `post_logomarca_remover`) | **fix real** — eram os 4 `except ValueError: pass` bare restantes: `<form method="post">` sem HTMX + `RedirectResponse("?ok=1", 303)` incondicional, redirecionando para uma URL com `?ok=1` mesmo quando a ação falhava (feedback enganoso). Agora `except ValueError as e:` → `RedirectResponse("?erro=" + quote(str(e)), 303)`, e a página de destino lê `request.query_params.get('erro')` num `alert-error` (Jinja auto-escapa, sem `\| safe`). Precedente: `financeiro.py` `.../transacoes/{id}?erro=nao_editavel`. Some de BR6 porque o redirect de erro agora contém `status_code=303` dentro do `except` (limitação conhecida do checker, não distingue redirect de erro HTTP) |

Resultado final (`python scripts/check_backend_conformance.py`): **BR6 de 18 → 0**;
`except ValueError:` seguido de `pass` isolado em `app/routers/` de 4 → 0. Suíte verde
(3144+ testes) e `check_conformance.py` sem bloqueantes. Commits: `b97b218` (Lote 1 — categoria T),
`e2b0f0e` (Lote 2 — categoria S), Lote 3 + fechamento de documentação neste commit.

> **Divergência coevolutiva registrada (Prompt 5/7, mantida):** a estimativa do prompt-fonte ("34
> ocorrências em 8 arquivos", com as amostras `atendimento.py:355` / `mensageria.py:322` /
> `pops.py:233`) não se confirmou contra o código: aqueles blocos **têm** `status_code=422/409`, só
> que depois de um dict de contexto longo — a janela fixa de "~15 linhas" da heurística original
> gerava falsos positivos. O verificador entregue usa escopo preciso (só o corpo do próprio
> `except`, até o primeiro dedent) e encontrou 18 casos reais.
>
> **Divergência coevolutiva (Onda 3):** o prompt-fonte da Onda 3 previu "BR6 ≤ 2 após os 3 lotes";
> o real foi **0**, porque a categoria S ganhou `# noqa` nos dois pontos (um por fix, um por
> visibilidade já garantida) e a categoria G saiu de BR6 de graça pelo `status_code=303` do redirect
> de erro. `especificacao_crud_lista_gerenciavel.md` § 11 ainda instruía `except ValueError: pass`
> como padrão de toggle — corrigido junto (§§ 4.4/9/11).
>
> **Atualização (item 17.41 do Backlog QiON):** a BR6 passou a reconhecer o toggle (corpo só com
> `erro = str(e)` e `aplicar_toast(..., erro=erro)` adiante na mesma função), `raise ErroTela`,
> `status_da_recusa(` e `aplicar_toast(..., erro=...)` no próprio `except`. Saíram os 12 `noqa: BR6`
> dos toggles; os 25 avisos que apareceram depois da Onda 3 (a maioria com a troca para
> `raise ErroTela`, item 1.37 do painel Achados de Uso) foram a 0, 5 deles com `noqa: BR6` em
> `financeiro.py` (`_detalhe_transacao_com_erro` devolve 409). Os 4 `noqa: BR6` de
> `mensageria.py` continuam.

### 9.6 BR9 — backlog (Prompt 5/7): filtros de data de router sem validação de formato

`check_br9()` (aviso não-bloqueante, implementado no Prompt 5/7) sinaliza função de
`app/routers/*.py` com parâmetro `data_inicio: str`/`data_fim: str` (nomes prefixados `ret_`
excluídos) cujo corpo não contém `fromisoformat`. Data malformada → `WHERE date(col) >= '...'` que
não bate com nada, sem erro.

> ✅ **Fechado na Onda 2.** Decisão de Augusto: **ignorar o filtro malformado + avisar por
> `X-Toast-Warning`** (nunca 422, nunca silêncio). Helper canônico
> `app/utils.py::sanitizar_periodo(data_inicio, data_fim) -> (inicio, fim, aviso)` — valida via
> `date.fromisoformat`, descarta o valor inválido (trata como filtro ausente) e monta a mensagem
> nomeando o(s) campo(s) descartado(s). `check_br9()` passou a aceitar `sanitizar_periodo(` como
> validador equivalente a `fromisoformat` (verificador + doc `especificacao_crud_lista_gerenciavel.md
> § 5.1` no mesmo commit). Cada rota chama `sanitizar_periodo` no corpo e, se `aviso`,
> `aplicar_toast(resp, aviso=...)`; os helpers `_ctx_*`/`_resolver_periodo`/`_filtros_auditoria_query`
> (recebem valores já limpos) levam `# noqa: BR9`. Resultado: `check_br9` volta a **0 avisos**.
>
> **Atualização (item 17.40 do Backlog QiON):** a BR9 passou a olhar só funções com decorador de
> rota (o mesmo critério da BR3, item 17.9); os helpers saíram da regra e os 9 `noqa: BR9` foram
> retirados.

Ocorrências originais (42, em 7 arquivos — as linhas abaixo são do estado pré-Onda 2):

| Arquivo | Nº | Funções (linha) |
|---|---|---|
| `app/routers/agendamentos.py` | 4 | `_resolver_periodo` (47), `_ctx_base` (73), `index` (100), `buscar` (152) |
| `app/routers/atendimento.py` | 2 | `relatorio` (501), `relatorio_buscar` (541) |
| `app/routers/documentos.py` | 4 | `index` (80), `buscar` (502), `gateway_pessoa` (562), `gateway_pessoa_buscar` (637) |
| `app/routers/financeiro.py` | 4 | `transacoes_index` (717), `transacoes_buscar` (750), `lote_novo` (1145), `lote_tabela` (1174) |
| `app/routers/identity_usuarios.py` | 3 | `_filtros_auditoria_query` (209), `auditoria_index` (256), `auditoria_buscar` (279) |
| `app/routers/mensageria.py` | 6 | `fila_buscar` (183), `fila_index` (565), `audit_log_buscar` (730), `audit_log_index` (769), `mensagens_recebidas_buscar` (811), `mensagens_recebidas_index` (844) |
| `app/routers/pacientes.py` | 19 | `_ctx_evolucao` (81), `_ctx_agendamentos` (103), `_ctx_documentos` (134), `_ctx_mensagens` (164), `_ctx_arquivos` (183), `_ctx_galeria` (246), `perfil_clinico` (632), `perfil_clinico_evolucao` (669), `perfil_clinico_evolucao_buscar` (692), `perfil_clinico_agendamentos` (716), `perfil_clinico_agendamentos_buscar` (761), `perfil_clinico_documentos` (808), `perfil_clinico_documentos_buscar` (855), `perfil_clinico_mensagens` (904), `perfil_clinico_mensagens_buscar` (936), `perfil_clinico_arquivos` (976), `perfil_clinico_arquivos_buscar` (1005), `perfil_clinico_galeria` (1037), `perfil_clinico_galeria_buscar` (1068) |

Referência de "como deveria ser": `app/routers/atendimento.py` valida com `date.fromisoformat(...)`
num `try/except ValueError` antes de usar a data.
