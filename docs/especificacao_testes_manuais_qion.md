# Especificação Técnica Canônica — Testes Manuais, Gestão de Defeitos e Validação de Conformidade do QiON

> Elaborado em 2026-08-07 sobre a base de código v1.46.3, com investigação real de
> `app/routers/` (19 arquivos, 331 handlers), `app/templates/` (167 arquivos), `docs/design_system.md`,
> `docs/especificacao_crud_lista_gerenciavel.md`, `docs/js_architecture.md`, `docs/template_architecture.md`
> e `docs/archive/plano_auditoria_performance.md` / `docs/archive/gate_release_performance.md` (modelo de plano+gate
> reaproveitado aqui). Revisa, corrige e expande `testes_manuais_qion.md` (rascunho conceitual do
> usuário, tratado exclusivamente como ponto de partida — ver §7).

Status: **metodologia definida; Decisões D1–D7 (§8) confirmadas por Augusto em 2026-08-07/08,
conforme recomendação, e D1, D5 e D6 revistas em 2026-11-18 (§8.2).** Execução do primeiro ciclo pendente
(escopo definido pela D5). Formalização
de P16 como regra canônica H11 (D3) **implementada** (commit `04e3124`) para `<button>`/`<form>`,
**estendida a `<select>`** (D7, commit `a67728d`) — ver §2 e §8. Este documento é vinculante para
qualquer sessão futura (humana ou Claude Code) que produza ou execute testes manuais no QiON.

---

## 0. Princípio norteador

O QiON não tem suíte E2E automatizada nem QA dedicado — a suíte `pytest` cobre unidade/integração
(`docs/prompt_estabilizacao_suite_testes.md`), não fluxo de usuário real em navegador. Testes manuais
são, hoje, a **única** validação de UX/HTMX/RBAC/impressão/assinatura ICP antes de release. O sistema tem
clínicas em uso real desde 20/11/2026. A criticidade mede o **efeito na liberação da versão** (mesmo modelo de
`docs/archive/gate_release_performance.md`), não tempo de resposta a incidente. Os testes rodam sempre com dados
fictícios, nunca na instalação de uma clínica.

Três eixos organizam a cobertura, na ordem em que este documento os detalha:

1. **Camada 1 — Padrões reutilizáveis (UI/UX & HTMX):** um conjunto fixo de comportamentos que se
   repete em toda tela de lista/CRUD do sistema. Testado uma vez por padrão, aplicado a cada módulo.
2. **Camada 2 — Matriz funcional por módulo:** regras de negócio específicas de cada área, cruzadas
   com **papel** (administrador/profissional/colaborador) e **ambiente** (desktop/VPS, ≤768px/desktop).
3. **Camada 3 — Jornadas de ponta a ponta:** fluxos reais que atravessam múltiplos módulos.

---

## 1. Escopo e dimensões de cobertura

| Dimensão | Valores | Fonte |
|---|---|---|
| Routers | 19 (`app/routers/*.py`) | contagem real |
| Route handlers | 331 (`@router.*`) | contagem real |
| Templates | 167 (`app/templates/**/*.html`) | contagem real |
| Papéis (RBAC) | `administrador`, `profissional`, `colaborador` | `docs/especificacao_identity_multiusuario.md`, [[qion-overview]] |
| Ambiente de execução | Desktop (`QUION_SECURE_COOKIES=false`) · VPS/produção (`QUION_SECURE_COOKIES=true`) | `app/routers/identity.py` |
| Viewport | Desktop (>768px) · Mobile (≤768px, breakpoint único) | `docs/design_system.md` §Responsividade |
| Certificado ICP | A1 (PKCS#12+Fernet) | `docs/papelaria_documentos.md` |

Cobertura "100% das telas e rotas" (pedido do usuário) não significa 331 casos únicos: rotas de
**toggle** (`/{id}/ativar`, `/desativar` — §4.4 do CRUD spec) e as duplas **GET / vs GET /buscar**
(§4.2) compartilham o mesmo padrão testado na Camada 1; o esforço de Camada 2 se concentra nas
regras de negócio que **não** são genéricas.

---

## 2. Camada 1 — Padrões Reutilizáveis de UI/UX & HTMX

Cada linha abaixo é um **caso de teste único**, executado uma vez por módulo com lista/CRUD
(atualmente ~15 módulos com listagem gerenciável). Fonte: regra canônica real, não convenção
inventada — onde a regra ainda não é canônica, a coluna "Fonte" diz isso explicitamente.

| # | Padrão | Comportamento esperado (canônico) | Fonte | Verificador automático |
|---|---|---|---|---|
| P1 | Busca com debounce | Dispara em `input changed delay:300ms` — nunca só no Enter/clique | `especificacao_crud_lista_gerenciavel.md` §10 | — (comportamental) |
| P2 | Busca sem resultados | Tabela renderiza vazia dentro de `#tabela-{slug}` com `aria-live="polite"`, sem quebrar layout | §10 | `check_html_conformance.py` (L1) |
| P3 | Limpar busca | Botão usa `data-clear="#busca"` (hook delegado, sem `onclick`); restaura listagem original via `htmx.trigger(input,'input')` | §10.1 | `check_js_conformance.py` |
| P4 | Caracteres especiais na busca | Acentos/ç/aspas/`<script>` não quebram a query nem escapam para o DOM sem sanitização — proteção estrutural via `normalize(col) LIKE normalize(?)` (nunca `LIKE ?` puro) e autoescape Jinja2 | `especificacao_crud_lista_gerenciavel.md` §5.1 (regra BR1/BR2) | `check_backend_conformance.py` |
| P5 | **Filtro "Todos"/campo vazio não derruba a busca** | Select "Todos" ou campo vazio em filtro HTMX chega como `""`; endpoint usa `query_int_opcional`, nunca `int \| None` direto — **não pode devolver 422** | §4.6 (regra BR3, **vinculante**) | `check_backend_conformance.py` (BR3) |
| P6 | Paginação assíncrona | Clique na página N troca só `#tabela-{slug}` (nunca cabeçalho/menu); `hx-push-url` reflete `?page=N&q=...` na URL do navegador | §10 | `check_html_conformance.py` |
| P7 | Filtro preservado na paginação | Botões de página usam `hx-include="#busca"` (ou o form de filtros completo) — filtro não se perde ao trocar de página | §10 | — |
| P8 | Indicador de carregamento | `hx-indicator` + `.htmx-indicator` visível durante requisição | §10 | `check_html_conformance.py` |
| P9 | Barra de filtros com 2+ controles | Usa `.filter-bar` + `.filter-bar-group`/`.filter-label` em `<form>` próprio, nunca `.search-bar` (regra CR4, vinculante) | `design_system.md` §Barra de filtros | `check_html_conformance.py` (CR4) |
| P10 | Chips de filtro (`.chips-section`) | Fica **dentro** do `<form>` de filtros; campo oculto `*_tocado` distingue "nenhum filtro" de "usuário desmarcou tudo" | `design_system.md` §Barra de filtros | — |
| P11 | PRG — criação/edição/exclusão | Sempre `303` + destino correto (`/{id}?ok=1` criação; `/?ok=1&_anchor={slug}-row-{id}` edição; `/?ok=1` exclusão) | `especificacao_crud_lista_gerenciavel.md` §4.3 | — |
| P12 | Erro de validação (422) | Re-renderiza o **mesmo** template/modal com `status_code=422`, preserva dados digitados (`dados=dict(form)`), não fecha modal | §4.3, §4.5 | — |
| P13 | Navegação por âncora pós-ação | Retorno de edição/exclusão rola até `id="{slug}-row-{id}"` (regra L4) | `design_system.md` §Navegação por âncora (L1–L4) | `check_html_conformance.py` |
| P14 | Toggle ativar/desativar | Retorna só o `<tr>` atualizado (nunca redirect); o pedido grava o valor pedido, sem inverter o atual; ação recusada avisa e a linha volta ao estado real | §4.4 | — |
| P15 | Modal — abrir/fechar | `data-modal-open`/`data-modal-close` (sem `onclick`); overlay fecha só ao clicar no overlay, não na `.modal-box` | `design_system.md` §Modal | `check_js_conformance.py` |
| P16 | **Prevenção de duplo clique/duplo envio** | Elemento com `hx-post`/`hx-put` desabilitado durante a requisição HTMX (`hx-disabled-elt="this"` em botão/`<select>` autônomo; `hx-disabled-elt="find button[type='submit']"` em `<form>`) | `template_architecture.md` (regra H11) | `check_html_conformance.py` (H11) |
| P17 | Rota restrita por posse (RBAC) | 404 (não existe) ≠ 403 (existe, não é o dono); botões/redirects checam a mesma posse do backend antes de exibir/apontar | `especificacao_crud_lista_gerenciavel.md` §4.7 (vinculante, checklist manual — sem verificador automático) | — (revisão manual/code review) |
| P18 | Cache-busting em página standalone | Todo `<link>`/`<script>` estático usa `?v={{ _sv }}` | `template_architecture.md` (regra H10) | `check_html_conformance.py` (H10) |
| P19 | Favicon em página standalone | `<link rel="icon">` presente | `template_architecture.md` (regra H9) | `check_html_conformance.py` (H9) |
| P20 | Sidebar sem flicker | Estado (`qion_sidebar_collapsed`, `qion_group_*`) via cookie server-side, não pisca ao carregar | [[qion-overview]] | — |
| P21 | Drawer mobile (≤768px) | Menu lateral vira painel deslizante fechado por padrão; tocar fora ou escolher um item fecha | `design_system.md` §Drawer de navegação (mobile) | — |
| P22 | Trilha de auditoria | Toda mutação relevante (criar/editar/excluir/toggle) gera 1 registro imutável em `/identity/usuarios/auditoria`, visível com o `antes`/`depois` correto | [[qion-overview]] módulo Identidade | — (revisão manual — sem verificador) |
| P23 | Filtro dinâmico com busca-por-digitação | Select de filtro cujas opções vêm de consulta ao banco é migrado para o padrão de busca-por-digitação (typeahead); enum fixo em código permanece select nativo | `design_system.md` §Barra de filtros | `check_html_conformance.py` (CR5) |
| P24 | Retorno de criação/edição preserva contexto | Cancelar ou salvar um formulário de novo/editar modelo de POP a partir de uma página/filtro/tamanho de página específico devolve o usuário exatamente a esse contexto, não à página 1 "crua" | `especificacao_crud_lista_gerenciavel.md` §8.1 | `tests/routers/test_pops.py` |
| P25 | Tamanho de página preservado ao filtrar | Trocar um filtro ou digitar numa busca, numa lista com tamanho de página configurável, mantém o page_size escolhido (não volta para o padrão) | `especificacao_crud_lista_gerenciavel.md` §10 | `check_html_conformance.py` (CR6) |
| P26 | Recalcular página ao trocar tamanho | Numa lista paginada, navegar até uma página > 1, trocar o tamanho de página no seletor: o registro que estava visível antes da troca vira o **primeiro item exibido** na nova janela (offset real via `primeiro_registro`, não só "em algum lugar visível") | `especificacao_crud_lista_gerenciavel.md` §10 | `tests/test_utils.py`, `tests/routers/test_agendamentos.py` |
| P27 | Botão de limpar em campo de busca/autocomplete de seleção única | Todo campo de busca com seleção persistida (paciente, profissional, pessoa, operadora, categoria, serviço, usuário, órgão regulador etc.) tem um botão de limpar embutido à direita do input, ícone de borracha, que limpa o texto e a seleção e, quando aplicável, refaz a busca/lista | `design_system.md` § Campo de busca/autocomplete (seleção única) | `check_html_conformance.py` (H12) |

**P5 é o caso mais importante da Camada 1.** É a única regra desta tabela com **recorrência
documentada de bug em produção** (auditoria/filas v1.30.x, POPs v1.34.x — texto da própria regra
BR3). Todo módulo com filtro por `select` (não só busca por texto) deve testar explicitamente
"selecionar 'Todos' depois de já ter filtrado" como primeiro caso, não como caso de borda.

**P17 não tem verificador automático** — depende de teste manual ou revisão de código para todo
módulo novo (nota de checklist manual já explícita na própria especificação do CRUD). **P16 passou
a ter verificador automático** (`check_html_conformance.py`, regra H11) — ver Decisões D3 e D7,
**Implementado para `<button>`/`<form>`/`<select>`**.

---

## 3. Camada 2 — Matriz Funcional por Módulo

### 3.1 Catálogo de casos (`tests/manual/`)

O **catálogo** diz o que testar e fica no repositório, um arquivo por módulo da §3.2 (`AGE.yml`), mais `P.yml` (§2) e
`J.yml` (§4). O **resultado** de cada rodada (situação, defeito e versão) fica nas Issues, pelo formulário "Resultado de
ciclo de testes" (decisão de 2026-11-18, §8.2). Nunca se escreve resultado no catálogo.

Cada arquivo tem `modulo`, `onda` (a da §5; `P.yml` não tem) e `casos`. Cada caso tem todos os campos abaixo:

| Campo | O que traz |
|---|---|
| `id` | `AGE-03` nos módulos, `P5` nos padrões e `J2` nas jornadas. ID de caso retirado não é usado de novo |
| `titulo` | Nome curto do que se testa, numa linha só |
| `modulos` | Só em `P.yml`: módulos em que o padrão se aplica; o caso roda uma vez em cada um |
| `papeis` | `administrador`, `profissional`, `colaborador` ou `sem-login`; o caso roda uma vez com cada um |
| `ambiente` | `qualquer`, `computador` (instalação local) ou `servidor` |
| `viewport` | `computador` (mais de 768 px), `celular` (até 768 px) ou `ambos` (repetir nos dois) |
| `regra` | Arquivo do repositório que define o comportamento; depois de um espaço, a seção |
| `pre_condicoes` | O que precisa existir antes, sempre com dados fictícios |
| `passos` | Uma ação por linha, com o nome que aparece na tela |
| `esperado` | O que tem de acontecer, sem interpretação |
| `criticidade` | Pior efeito se o caso falhar: `bloqueante`, `alta`, `media` ou `baixa` (§6.2). A triagem decide a do defeito |
| `automatizavel` | `true` quando o caso pode virar teste automatizado de ponta a ponta (item 6.8) |

Quem muda uma tela ou uma regra de papel confere se o caso dela continua certo e corrige os dois juntos.

**Verificador:** `scripts/check_casos_conformance.py`, que roda em `scripts/check_conformance.py` (domínio `casos`): CT1
(campo que falta, sobra ou tem valor fora da lista), CT2 (arquivo ou ID fora do padrão ou repetido), CT3 (padrão da §2,
módulo da §3.2, jornada da §4 ou onda da §5 diferente do catálogo) e CT4 (`regra` que aponta arquivo que não existe). Ele não
confere se o texto do caso ainda descreve o sistema.

**Onde testar:** `docs/runbook_ambiente_teste_comunitario.md` monta a instalação local, com usuários dos três papéis e dados
fictícios, e diz que casos não dá para testar nela.

**Rodada de testes:** `python scripts/gerar_ciclo_testes.py --onda 1` imprime a tabela da onda, pronta para o campo
"Resultados" do formulário. `--onda continuo` traz `AUD`, `CFG`, `DSH` e `API` (no formulário, "Casos avulsos"), e
`--modulo AGE` traz um módulo só, para a regressão da §6.4.

### 3.2 Grupos de módulo (mapeados aos routers/templates reais)

| Prefixo | Área | Routers | Templates | Dimensão RBAC crítica |
|---|---|---|---|---|
| `IDN` | Identidade/Multiusuário | `identity.py`, `identity_usuarios.py` | `identity/` | Convite, papéis, "Enviar código de verificação" (não vale para o administrador); lista e detalhe recusados ao `profissional` |
| `AUD` | Auditoria | (parte de `identity_usuarios.py`) | `identity/auditoria*` | Restrito a `administrador`; filtro "Todos" (P5) |
| `AGE` | Agendamento/Calendário | `agendamentos.py`, `calendario.py` | `agendamentos/`, `calendario/` | Elegibilidade de profissional; seleção de agenda p/ admin/colaborador com 2+ profissionais; Calendário recusado ao `profissional` |
| `ATD` | Atendimento | `atendimento.py` | `atendimento/` | `profissional` só vê próprios agendamentos; contexto propagado (mudar status/remarcar/reabrir) |
| `PRT` | Prontuário Eletrônico | `prontuarios.py` | `prontuarios/` | §4.7 — 404 vs 403 por posse (bug real corrigido v1.44.1); botão "+ Novo" só para dono |
| `DOC` | Documentos | `documentos.py`, `editor_imagens.py` | `documentos/` | RBAC por ação (Editar = dono, admin ou colaborador; Finalizar/Assinar = dono; Reabrir/Cancelar/Remover = dono ou admin); assinatura ICP A1; VALIDAR ITI |
| `FIN` | Financeiro | `financeiro.py` | `financeiro/` | Recusado ao `profissional`, que só vê Minhas Comissões; estorno restrito a admin; comissão só leitura em autoatendimento |
| `MSG` | Mensageria/WhatsApp | `mensageria.py`, `whatsapp.py` | `mensageria/`, `whatsapp/` | Mensagens recusadas ao `profissional`; configuração do WhatsApp só do admin; opt-in hard-block; janela 24h Meta; link "Enviar via WhatsApp" só com template `APPROVED` |
| `POP` | POPs | `pops.py` | `pops/` | Recusado ao `profissional`; `colaborador` lista e imprime; só o admin cadastra |
| `PES` | Cadastros — Pessoas | `pessoas.py`, `pessoas_juridicas.py`, `pacientes.py` | `pessoas/`, `pessoas_juridicas/`, `pacientes/` | Menu "Cadastros" oculto p/ `profissional`; "tornar usuário" restrito admin/colaborador; Empresas e mesclagem só do admin; paciente sem vínculo responde 404 ao `profissional` |
| `PRF` | Profissional | `profissional.py` | `profissional/` | Campos obrigatórios (ocupação/especialidade/identidade); comissão somente leitura em autoatendimento |
| `SRV` | Serviços | `servicos.py` | `servicos/` | CRUD simples; recusado ao `profissional` |
| `IMP` | Importação CSV | (rotas dentro de `servicos.py`, `calendario.py`, `prontuarios.py`, `documentos.py`, `financeiro.py`, `pops.py`, `identity_usuarios.py`) e `implantacao.py` | `importacao/`, `implantacao/` | Motor genérico — testar 1x por domínio importável (8 hoje); importação de outro sistema só do admin e só quando ligada |
| `DSH` | Dashboard | `dashboard.py` | `dashboard/` | Cards/abas ocultos por papel (ex.: card "Mensagens" oculto p/ profissional) |
| `API` | API pública/integrações | `api.py` | — | `GET /api/pacientes` filtrado por profissional autenticado |
| `CFG` | Configurações/Identity | `identity.py` (config) | `identity/configuracoes*` | Badge ambiente; domínio `QUION_PUBLIC_BASE_URL`; cartões da empresa, do WhatsApp, do e-mail, da importação e da identidade só do admin |

`IMP` e `CFG` não são routers próprios — são recortes funcionais dentro de routers existentes;
mantidos como grupos separados porque testam uma regra de negócio distinta da tela-mãe.

### 3.3 Regra de amostragem por papel/ambiente

Testar as **3** combinações de papel só é obrigatório em rotas que a Camada 1 (P17) ou a spec do
módulo declaram como RBAC-sensíveis (coluna "Dimensão RBAC crítica" acima). Nos demais casos,
1 papel representativo basta — evita explosão combinatória sem perder cobertura de risco real.
Ambiente (desktop/VPS) só duplica o caso quando o comportamento diverge por
`QUION_SECURE_COOKIES` (login/logout, badge de ambiente) — a maioria das telas é
idêntica nos dois ambientes.

---

## 4. Camada 3 — Jornadas de Ponta a Ponta (E2E)

Cada jornada é executada integralmente (sem pular etapas) e falha no primeiro passo que não
corresponder ao esperado gera 1 defeito por etapa quebrada (não 1 por jornada).

| ID | Jornada | Módulos atravessados | Pontos de risco conhecidos (grounded no código) |
|---|---|---|---|
| J1 | Convite → cadastro → 1º acesso → dados profissionais e horários | Identity, Profissional, WhatsApp (opcional) | Convite duplicado bloqueado; convite usado ou revogado não abre de novo; profissional sem dados ou sem horários é levado ao cadastro que falta |
| J2 | Agendamento → confirmação WhatsApp → atendimento → Ficha de Evolução → documento assinado ICP → envio WhatsApp | Agendamento, Atendimento, Prontuário, Documentos, ICP, Mensageria | Elegibilidade de profissional; botão "Ficha de Evolução" só com prontuário existente; botão "Assinar" só com certificado ativo; "Enviar via WhatsApp" só com template `APPROVED` |
| J3 | Verificação pública de documento assinado (sem sessão) — link, QR `/verificar`, QR VALIDAR ITI | Documentos | 404 idêntico p/ hash errado e doc inexistente (anti-enumeração); 3 métodos do protocolo VALIDAR (URL, QR, `_format` JSON) |
| J4 | Atendimento particular → receita → baixa financeira com parcelamento → comissão automática do profissional | Atendimento, Financeiro | Sugestão de valor a partir dos serviços; rateio proporcional; ajuste de centavos na última parcela |
| J5 | Atendimento por convênio → lote de operadora → baixa em lote | Atendimento, Financeiro | Filtro de agendamentos elegíveis por operadora/período; inclusão manual fora do período |
| J6 | Importação em lote (implantação legada) — `--dry-run` → `--executar` → validação de anexos | Tela `/implantacao` ou script `implantacao.py`, Pessoas, Agendamentos, Documentos, Prontuários | Bloqueio de reexecução de pacote já implantado; validação de anexo por magic bytes no dry-run |
| J7 | Opt-in WhatsApp → lembrete D-1 → confirmação de presença → resposta dentro da janela 24h no chat | Mensageria, WhatsApp | Lembrete D-1 em fim de semana não recua; clique após horário do atendimento é ignorado; janela 24h Meta |
| J8 | POP — categoria → modelo com imagem (Quill) → impressão PDF | POPs | Cabeçalho PJ/PF automático; PDF sem persistir em disco |
| J9 | Ação administrativa (ex.: transferir papel de admin) → trilha de auditoria → filtro "Todos" | Identity, Auditoria | Config WhatsApp migra na mesma transação da troca de admin (v1.29.0); filtro "Todos" (P5) |
| J10 | Responsividade — repetir J2 (recorte Agenda+Atendimento) em viewport ≤768px | Agendamento, Atendimento | Sem drag/resize por toque; altura do calendário sem truncar expediente; o painel flutuante de mensagens não aparece no celular |

J2 é a jornada âncora citada no rascunho original — mantida e expandida com os pontos de risco
reais (o rascunho não citava nenhum).

---

## 5. Sequenciamento e Priorização

Ordem de execução por **onda**, respeitando dependência de dados (não se testa Atendimento sem
Pessoas+Profissional cadastrados) e criticidade (auth quebrado invalida todo o resto):

| Onda | Módulos | Por quê nesta posição |
|---|---|---|
| 0 | `IDN` (auth, papéis, convite) | Todo módulo depende de sessão autenticada e papel correto — bug aqui invalida testes posteriores |
| 1 | `PES`, `PRF`, `SRV` (Cadastros base) | Dados-semente para Agendamento/Atendimento/Financeiro; sem eles a Onda 2 não tem massa de teste |
| 2 | `AGE`, `ATD` | Núcleo operacional diário; depende só da Onda 1 |
| 3 | `PRT`, `DOC` (incl. ICP) | Depende de um atendimento concluído (Onda 2) |
| 4 | `FIN` | Depende de agendamento concluído (Onda 2) e, para comissão, de `PRF` (Onda 1) |
| 5 | `MSG` | Depende de `PES` (telefone/opt-in) e de templates/finalidades já aprovados; consome eventos de `AGE`/`DOC` |
| 6 | `POP`, `IMP` | Baixo acoplamento com o restante — podem rodar em paralelo a partir da Onda 1 |
| 7 | `J1`–`J10` (Camada 3) | Só depois que os módulos individuais das Ondas 0–6 estão verdes — jornada quebrada com causa em módulo isolado gera retrabalho de triagem |
| contínuo | `AUD`, `CFG`, `DSH`, `API`, viewport ≤768px (P21, J10) | Cross-cutting — testado inline a cada mutação relevante da Onda correspondente, não como onda isolada |

`DSH` e `API` são testados ao final de cada onda relevante (Dashboard reflete dados de todos os
módulos; API pública é consumida por integrações externas, sem UI própria a testar).

---

## 6. Ciclo de Vida de Defeitos

### 6.1 Protocolo de registro (campos obrigatórios)

O registro é feito pelo formulário `.github/ISSUE_TEMPLATE/defeito.yml`, no lugar indicado em
`docs/protocolo_gestao_defeitos_qion.md` §1; resumo dos campos:

| Campo | Obrigatório | Nota |
|---|---|---|
| ID | automático | Número da Issue (`#N`) |
| Título | sim | Curto, descreve sintoma observável |
| Módulo/Área | sim | Prefixo da tabela §3.2 |
| Caso de teste de origem | quando houver | ID do caso (§3.1) ou da jornada (§4) |
| Passos para reprodução | sim | Numerados, sem ambiguidade — outro executor deve reproduzir sem perguntar nada |
| Comportamento esperado | sim | Citar regra canônica quando existir (P1–P27, §3.2, §4.6/§4.7 do CRUD spec) |
| Comportamento observado | sim | Literal, sem interpretação |
| Logs de backend | quando houver erro 4xx/5xx | Trecho do console `uvicorn` |
| Logs de console/network | quando o sintoma é "não faz nada" | Aba Network do DevTools — status HTTP + payload; aba Console — erro JS |
| Criticidade | sim | Ver §6.2 |
| Versão/commit do ambiente | sim | `CHANGELOG.md` (ex.: `1.46.3`) + hash do commit se disponível |
| Papel/ambiente/viewport | sim | Reproduz em qual combinação; testar se reproduz nas outras antes de fechar o registro |

### 6.2 Criticidade (efeito na liberação da versão, não SLA de incidente)

Mesmo espírito de `docs/archive/gate_release_performance.md`: a criticidade mede o **efeito na liberação da
versão**, não tempo de resposta a incidente. Cada nível é um rótulo `sev:` da Issue.

**Falha de RBAC ou dado exposto nunca vai para Issue pública**, em nenhum nível: segue o canal privado do
`SECURITY.md`.

| Nível | Critério | Efeito no gate |
|---|---|---|
| 🔴 Bloqueante | Perda/corrupção de dado clínico ou financeiro; falha de RBAC (usuário vê/altera dado de outro papel/dono — violação de §4.7); assinatura ICP inválida; fluxo de pagamento/comissão incorreto | Bloqueia a versão até corrigir e reexecutar Camada 3 relacionada |
| 🟠 Alta | Funcionalidade principal do módulo não funciona (ex.: filtro "Todos" derruba a lista — P5); erro 500/422 não tratado em fluxo comum | Bloqueia o módulo (não o release inteiro) até correção; regressão obrigatória no módulo |
| 🟡 Média | Comportamento incorreto mas contornável (ex.: mensagem de erro genérica, paginação sem preservar filtro) | Registrado, correção agendada para o ciclo corrente; não bloqueia gate se não houver alternativa em Bloqueante/Alta pendente |
| 🟢 Baixa | Cosmético (alinhamento, copy, ícone) — sem impacto funcional | Backlog; não bloqueia gate |

### 6.3 Fluxo de triagem, correção e reteste

O passo a passo, os rótulos e quem faz cada etapa estão em `docs/protocolo_gestao_defeitos_qion.md` §3 a §5. O que
não muda:

1. A Issue aberta passa pela triagem, que confirma a criticidade.
2. A correção sai por um prompt em `docs/` com nome descritivo, que cita `#N` no texto, e só é aceita com `pytest` verde
   e `check_conformance.py` com saída 0 (regra do `CLAUDE.md`).
3. Reteste manual do caso original: mesmo cenário, mesmo papel, mesma tela.
4. Regressão dirigida (§6.4) no módulo corrigido e nos que dependem dele.

Regra: **toda Issue fecha à mão**. Defeito 🔴 ou 🟠 **não fecha só porque a correção foi commitada**: fecha depois que
outra pessoa, e não quem corrigiu, repete o cenário original. Defeito 🟡 ou 🟢 fecha quando sai a versão com a
correção.

### 6.4 Matriz de Testes de Regressão

Regressão não é "reexecutar tudo" — é dirigida por **acoplamento real**, usando o mapa de
dependência da §5 (uma correção em `PES` exige regressão em `AGE`/`ATD`/`FIN`/`MSG`, que
consomem dados de Pessoas; uma correção em `POP` não exige regressão em mais nada, por baixo
acoplamento):

| Módulo corrigido | Regressão obrigatória em |
|---|---|
| `IDN` | Todos (todo módulo depende de sessão/papel) |
| `PES`, `PRF`, `SRV` | `AGE`, `ATD`, `DOC`, `FIN`, `MSG` (consumidores diretos) |
| `AGE`, `ATD` | `PRT`, `DOC`, `FIN`, `MSG` (dependem de agendamento/atendimento) |
| `DOC` | `MSG` (envio de documento), `J2`, `J3` |
| `FIN` | `PRF` (comissão), `J4`, `J5` |
| `MSG` | `J2`, `J7` |
| `POP`, `IMP` | Nenhum módulo consumidor direto — regressão restrita ao próprio módulo |
| Qualquer módulo com mutação | `AUD` (P22 — a mutação corrigida ainda gera registro de auditoria correto) |

Toda correção de defeito 🔴/🟠, além da regressão manual dirigida acima, também deve manter
`pytest` verde e `check_conformance.py` saída 0 (gate automático já vinculante — este documento
não o substitui, apenas amarra o reteste manual a ele).

---

## 7. Revisão do rascunho original (`testes_manuais_qion.md`)

| Item do rascunho | Veredito | Ajuste |
|---|---|---|
| Modelo em 3 camadas | **Mantido** | Estrutura correta; camadas 2 e 3 foram aterradas em routers/templates/regras reais (o rascunho era genérico) |
| "Busca dispara ao digitar (debounce) ou só no Enter?" | **Corrigido — não é uma pergunta aberta** | Regra canônica já existe e é única: `delay:300ms` sempre (§10 do CRUD spec) — P1 |
| Checklist de busca/paginação/formulário | **Mantido e expandido** | 4 itens do rascunho → 27 padrões (P1–P27), cada um com fonte real e verificador quando existe |
| "Prevenção de duplo clique" como padrão já estabelecido | **Corrigido — é uma lacuna, não um padrão** | `hx-disabled-elt` existe em só 3 pontos do sistema; tratado como P16 com decisão em aberto (D3), não como regra já vinculante |
| Caracteres especiais / SQL/HTML injection como risco a validar | **Corrigido — já mitigado estruturalmente** | `normalize()` parametrizado (BR1/BR2) + autoescape Jinja2; teste manual passa a ser **confirmação de defesa em profundidade**, não descoberta de vulnerabilidade |
| Matriz de casos (planilha com ID/Módulo/Ação/Esperado/Status) | **Mantido** | A estrutura do rascunho é sólida e virou os campos do catálogo (§3.1), que aposentou a planilha (§8.2), com três campos que o rascunho não tinha: papel, ambiente e viewport, essenciais num sistema multiusuário |
| Jornada clínica única (agendamento → receita → ICP → WhatsApp) | **Mantida como J2, expandida** | Rascunho tinha 1 jornada; este documento define 10 (J1–J10), cobrindo financeiro, importação, verificação pública, auditoria e mobile — ausentes no rascunho |
| Dica de DevTools (Console/Network) | **Promovida** | De "dica" para campo obrigatório do registro de defeito (§6.1) |
| Responsividade como "dica" de execução | **Promovida a dimensão de primeira classe** | Vira o campo `viewport` do catálogo (§3.1) e jornada dedicada J10, em vez de nota à parte |
| RBAC/multiusuário (3 papéis) | **Ausente no rascunho — adicionado** | O rascunho não menciona papéis em nenhum ponto; é a lacuna mais relevante, dado que o QiON é multiusuário desde a v1.25.0. Adicionado como dimensão obrigatória (§3.1, §3.3) e como padrão P17 |
| Gestão de defeitos e regressão | **Ausente no rascunho — adicionado** | Rascunho não tratava ciclo de vida de defeito nem regressão; §6 inteiro é novo |

---

## 8. Decisões (confirmadas — implementar conforme abaixo)

Confirmadas por Augusto em 2026-08-07, todas conforme a recomendação (default) originalmente
proposta — nenhuma alternativa foi adotada.

| # | Decisão confirmada | Status de implementação |
|---|---|---|
| D1 | A matriz de casos (§3) e o registro de defeitos (§6.1) ficariam numa planilha fora do repositório | **Superada em 2026-11-18** (§8.2) |
| D2 | `docs/protocolo_gestao_defeitos_qion.md` permanece documento separado desta especificação | **Implementado** — arquivo já criado em `docs/` |
| D3 | P16 (prevenção de duplo clique) será formalizado como regra canônica nova — próxima livre na numeração de `template_architecture.md` é `H11` (H1–H10 já existem), com verificador em `check_html_conformance.py` (padrão de `check_h9()`/`check_h10()`) | **Implementado para `<button>`/`<form>`** — commit `04e3124` (2026-08-07 18:07:58), via `docs/archive/prompt_formalizar_prevencao_duplo_clique.md`: `H11` especificada em `template_architecture.md`, `check_h11()` em `check_html_conformance.py` no mesmo commit, teste `test_check_html_conformance_h11.py`, retrofit de todos os `<button>`/`<form>` com `hx-post`/`hx-put` (18 dos 19 originalmente diagnosticados + 1 caso adicional surgido depois do diagnóstico, em `atendimento/agendamentos/detalhes.html`). O 19º item do diagnóstico original (`partials/mensageria/template_linha.html`, um `<select hx-post>`) foi endereçado pela D7 abaixo |
| D4 | Amostragem RBAC (§3.3): 1 papel representativo é suficiente fora das linhas marcadas "RBAC crítica" (tabela §3.2) | **Implementado** — já refletido em §3.3, sem ação adicional |
| D5 | Escopo do 1º ciclo de execução: Ondas 0–3 (`IDN`→`PES/PRF/SRV`→`AGE/ATD`→`PRT/DOC`) — caminho crítico clínico completo até documento assinado | **Define o próximo passo** — execução do 1º ciclo ainda não iniciada |
| D6 | O número do defeito não é reaproveitado no nome do prompt de correção: o prompt em `docs/` tem nome descritivo próprio e cita o defeito no texto | **Vigente**, com o número da Issue (`#N`) desde 2026-11-18 (§8.2) |
| D7 | Estender H11/`check_h11()` para cobrir `<select hx-post>`/`<select hx-put>` (achado pós-execução da D3; caso real: `partials/mensageria/template_linha.html`), exigindo `hx-disabled-elt="this"` no próprio `<select>` | **Implementado** — commit `a67728d`, via `docs/archive/prompt_estender_h11_select.md`: `H11` em `template_architecture.md` menciona `<select>` como terceiro padrão, regex do verificador renomeada para `HX_MUTATE_ELEMENT_RE` e estendida, 2 testes novos em `test_check_html_conformance_h11.py` (8 no total), `template_linha.html` retrofitado |

**D3 e D7 estão implementados** — texto normativo em `template_architecture.md` (H11 cobre
`<button>`/`<form>`/`<select>`) + verificador `check_h11()` em `check_html_conformance.py`,
executados via `docs/archive/prompt_formalizar_prevencao_duplo_clique.md` (D3) e
`docs/archive/prompt_estender_h11_select.md` (D7).

### 8.1 Artefatos operacionais vivos — regra encerrada

Até 2026-11-18, esta seção mandava guardar planilhas editadas à mão numa pasta de nuvem, fora do repositório. Nenhum
artefato do projeto segue mais essa regra: o catálogo de casos vai para o repositório e os resultados vão para as
Issues (§8.2).

### 8.2 Decisões de 2026-11-18 (itens 6.1 e 6.7 do backlog)

| Decisão | O que muda |
|---|---|
| Três planos separados | Catálogo de casos no repositório (`tests/manual/`, item 6.3), execução e defeitos em Issues, liberação pelo marco (milestone) da versão |
| D1 superada | A planilha deixa de existir como registro e não é migrada: o catálogo recomeça a partir deste documento |
| D5 revista | O 1º ciclo segue com as Ondas 0–3, registrado pelo formulário "Resultado de ciclo de testes", uma Issue por onda |
| D6 revista | O defeito é o número da Issue (`#N`). Continua valendo que o prompt de correção tem nome descritivo e cita o defeito no texto |
| Fechamento | Sempre à mão: 🔴/🟠 só com reteste de outra pessoa; 🟡/🟢 quando sai a versão |
| Canal privado | Falha de RBAC e dado exposto seguem o `SECURITY.md`, nunca Issue pública |
| Ambiente de teste da comunidade | Instalação local com dados fictícios: `docs/runbook_ambiente_teste_comunitario.md` (item 6.5) |
| Teste automatizado de ponta a ponta | Depois do 1º ciclo por Issues, começando pelos casos estáveis da Camada 1 (item 6.8) |

---

## 9. Critérios de aceite deste ciclo de formalização

- [x] Este documento revisado por Augusto; decisões D1–D6 confirmadas via comentário de revisão
      (2026-08-07, conforme convenção do projeto) — ver §8
- [x] `docs/protocolo_gestao_defeitos_qion.md` criado (D2 confirmada — mantido separado)
- [x] Planilha de casos criada e semeada com os grupos de módulo da §3.2 (D1, superada em 2026-11-18)
- [x] `qion-overview.md` (memória) referencia este documento na seção "Docs de referência em `docs/`"
- [x] Nenhuma regra deste documento contradiz `padroes_canonicos.md`, `design_system.md`,
      `js_architecture.md`, `template_architecture.md` ou `especificacao_crud_lista_gerenciavel.md`
      — em caso de conflito futuro, esses quatro têm precedência (são a fonte de verdade;
      este documento apenas os referencia para fins de teste)
- [x] Prompt de execução da regra `H11` (P16/D3) gerado —
      `docs/archive/prompt_formalizar_prevencao_duplo_clique.md` (2026-08-07)
- [x] Regra `H11` especificada em `template_architecture.md` + verificador `check_h11()` em
      `check_html_conformance.py`, commit `04e3124` — confirmado por inspeção direta do código
      (não apenas por relato), corrigindo nota de memória anterior que dizia "verificador pendente"
- [x] Todos os `<button>`/`<form>` com `hx-post`/`hx-put` retrofitados com `hx-disabled-elt`
- [x] Decisão D7 (escopo `<select>` em H11) confirmada e implementada — `partials/mensageria/template_linha.html` retrofitado, commit `a67728d`
- [x] `pytest`/`check_conformance.py` saída 0 confirmados ao vivo — 2287 passed, `check_conformance.py` saída 0 (sessão 2026-08-08, ambiente local)
- [ ] 1º ciclo de execução (Ondas 0–3, conforme D5) iniciado
