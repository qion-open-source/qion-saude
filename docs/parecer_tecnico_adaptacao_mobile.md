# Parecer Técnico — Adaptação do QiON para Dispositivos Móveis (Base Única de Código)

**Status:** parecer técnico para decisão — não é prompt de execução
**Stack de referência:** FastAPI + Jinja2 + HTMX 1.9 + CSS vanilla + JS modular `window.QiON` (SQLite puro, sem ORM)
**Autor da análise:** verificação direta do código em `C:\Dev\qion` (templates, CSS, JS, routers, PWA)
**Data:** 2026-07-23 (base: v1.32.2)

---

## 1. Objetivo

Avaliar a viabilidade de evoluir o QiON — nascido desktop-first e hoje multiusuário em VPS — para uso em dispositivos móveis, mantendo **uma única base de código**, com liberação gradual de telas essenciais e permanência das telas complexas no contexto desktop.

Escopo inicial proposto pelo autor do sistema:

1. **Autenticação** — Login, Recuperar Senha e Aceitar Convite.
2. **Agenda de Atendimentos** — visualização do dia corrente (default em mobile) e navegação entre dias.

O parecer cobre: viabilidade, impactos de navegação e componentes, e recomendações de arquitetura, conforme os padrões canônicos do projeto.

---

## 2. Estado atual verificado no código

| # | Achado | Evidência |
|---|---|---|
| 1 | O `<meta name="viewport" content="width=device-width, initial-scale=1.0">` **já existe** em `base.html` e nas páginas de autenticação — o app não é "desktop-only" no sentido técnico, apenas não foi adaptado | `app/templates/base.html:5`, `app/templates/identity/login.html:5`, `aceitar_convite.html:5` |
| 2 | As telas de autenticação são **standalone** (não estendem `base.html`) e usam `auth.css`, com caixa central `max-width: 380px; width: 100%` (`login-box`) / `480px` (`setup-box`) — já são essencialmente fluidas | `auth.css:1-2` (comentário), `auth.css:28-40`, `login.html:1-13` |
| 3 | O shell da aplicação autenticada é um flex fixo: `#app-root { display:flex }` com `#sidebar { width: var(--sb-w); position: sticky }` (240px, colapsável a 64px) — **não existe nenhum breakpoint que oculte ou transforme a sidebar** em telas estreitas | `sidebar.css:17-38`, `tokens.css:35-36` |
| 4 | Já existem media queries pontuais no CSS canônico: `layout.css:135` e `forms.css:176` colapsam `grid-2/grid-3/form-row` em `max-width: 768px`; `dashboard.css` tem 4 breakpoints próprios (480–1100px); alvos de toque WCAG 2.5.8 via `@media (pointer: coarse)` com `--touch-target: 44px` | `layout.css:135-138`, `forms.css:176-178`, `dashboard.css:49-121`, `sidebar.css:224-227`, `components.css:102`, `tables.css:150`, `tokens.css:170` |
| 5 | A Agenda usa **FullCalendar 6.1.11 via CDN** (com nota "substituir por vendor/ em produção"), com layout de duas colunas: painel lateral fixo de 210px (mini-calendário + legenda) + calendário principal, sem breakpoint | `atendimento/agendamentos/calendario.html:6-7,26-49`, `calendar.css:127-143`, `tokens.css:247` |
| 6 | A view default da agenda é `semana`, validada por `Literal["dia","semana","mes"]`; a view `dia` (`timeGridDay`) **já existe e funciona** — a mudança de default em mobile é decisão de apresentação, não de backend | `app/routers/atendimento.py:70`, `calendario.html:62-63` |
| 7 | A agenda é **editável por drag-and-drop e resize** (`editable: true`), e clique em slot vazio (`dateClick`) abre o formulário de novo agendamento — interações hostis a touch (conflito com scroll, toques acidentais) | `calendario.html:120-123,147-157,167-214` |
| 8 | Admins/colaboradores com 2+ profissionais são **redirecionados para `/atendimento/selecionar-profissional` antes da agenda** — essa tela está no caminho crítico do escopo mobile | `atendimento.py:81-83,545`, `templates/atendimento/selecionar_profissional.html` |
| 9 | O fluxo de autenticação inclui **`redefinir_senha.html`** (troca obrigatória de senha temporária) — usuário convidado/resetado no celular cai nela imediatamente após o login | `templates/identity/redefinir_senha.html`, memória do fluxo v1.28.0+ |
| 10 | **PWA já implantado**: `manifest.webmanifest` com `display: standalone` e `start_url: /atendimento`, service worker (`sw.js`), modo offline somente leitura (`offline-bar`) | `app/static/manifest.webmanifest:5-6`, `base.html:8,240-242,295-297`, `sw.js` |
| 11 | Estado da sidebar persiste em **cookies server-side** (`qion_sidebar_collapsed`, `qion_group_*`), togglado por `modules/ui.js` — qualquer drawer mobile precisa conviver com esse mecanismo | `modules/ui.js:74-83`, `base.html:26-28` |
| 12 | Tipografia base de inputs é **14px** (`--text-base: 0.875rem`) — abaixo de 16px, o iOS Safari aplica zoom automático ao focar campos de formulário | `tokens.css:52`, `forms.css` |
| 13 | RBAC/ownership e sessão são **inteiramente server-side** (v1.29.0+) — a "liberação de telas para mobile" não tem componente de segurança: é decisão exclusivamente de apresentação/UX | `especificacao_identity_multiusuario.md`, routers |

**Conclusão do levantamento:** a arquitetura SSR (Jinja2 + HTMX, sem SPA, sem build) é o cenário *mais favorável possível* para adaptação mobile com base única. O trabalho é de **CSS + pequenos ajustes de template/JS**, não de reengenharia. Os dois maiores itens estruturais são o shell de navegação (sidebar → drawer) e o comportamento touch da agenda.

---

## 3. Parecer de viabilidade

**Viável, com esforço moderado e risco baixo.** A estratégia proposta (base única + liberação seletiva de telas) é a correta para este projeto, pelas seguintes razões:

1. **Nenhuma tecnologia nova é necessária.** Design responsivo com media queries já é padrão praticado no CSS canônico (achado 4); o projeto proíbe frameworks CSS/JS e build — e nada no escopo exige violar isso.
2. **O PWA existente (achado 10) entrega a "experiência de app"** (ícone na home, standalone, offline somente leitura) sem app store, sem codebase paralela e sem custo de manutenção adicional.
3. **A segurança não muda.** Autorização continua no servidor (achado 13). "Restringir tela complexa ao desktop" deve ser tratado como orientação de UX (aviso), nunca como controle de acesso.
4. **O backend praticamente não é tocado.** A view `dia` já existe (achado 6); agenda mobile é seleção de view no cliente + CSS.

**Alternativas descartadas:** app nativo/híbrido (custo e codebase paralela injustificáveis); detecção de dispositivo por User-Agent no servidor (frágil, cacheável incorretamente, quebra o SSR canônico — a detecção correta é por viewport/`pointer: coarse` no cliente); tema mobile separado de templates (duplicação — anti-DRY).

---

## 4. Estratégia recomendada

**Adaptação responsiva progressiva com allowlist de telas mobile-ready.**

- **Breakpoint canônico único: `max-width: 768px`** — já é o valor dominante no CSS existente (achado 4). Registrar em `docs/design_system.md` como padrão vinculante. *Nota técnica:* media queries não aceitam `var()` — o valor será literal e documentado, como já ocorre hoje.
- **Telas mobile-ready** recebem adaptação completa (layout, alvos de toque, tipografia).
- **Telas não adaptadas** permanecem acessíveis, com um **aviso discreto e dispensável** em viewports estreitos ("Esta tela é otimizada para desktop") — sem bloqueio duro. Bloquear criaria becos sem saída (ex.: link de documento recebido por WhatsApp aberto no celular) e não protege nada que o RBAC já não proteja.
- **Sem fork de templates:** as mesmas rotas e os mesmos templates servem os dois contextos; a diferenciação é CSS-first, com JS mínimo onde inevitável (drawer, view inicial da agenda).

### Escopo por fases

| Fase | Conteúdo | Esforço |
|---|---|---|
| **A — Autenticação** | Login, Recuperar Senha, Aceitar Convite, **Redefinir Senha** (ver D4) | **P** — telas já quase prontas (achado 2); ajustes: padding da caixa em telas estreitas, fonte de inputs ≥ 16px no breakpoint (achado 12), `autocomplete` correto nos campos |
| **B — Shell de navegação** | Sidebar → drawer off-canvas + top bar mobile com hambúrguer em `base.html`/`sidebar.css`/`ui.js`; aviso "tela otimizada para desktop"; pré-requisito para qualquer tela autenticada | **M** |
| **C — Agenda** | View `dia` como default em mobile, navegação entre dias, painel mini-cal oculto, interações touch ajustadas, tela Selecionar Profissional (ver D5) | **M** |

Fases A e C são independentes entre si; C depende de B (a agenda estende `base.html`).

---

## 5. Impactos detalhados

### 5.1 Navegação (shell — `base.html` + `sidebar.css` + `modules/ui.js`)

É o único componente que exige mudança estrutural:

- **≤ 768px:** sidebar sai do fluxo (`position: fixed`, off-canvas à esquerda) e surge uma **top bar** fixa com botão hambúrguer + logo. Abertura via classe no `body`/`#sidebar` + overlay de fundo; fechamento por overlay, item clicado ou botão.
- **Estado:** o cookie `qion_sidebar_collapsed` (achado 11) passa a ser ignorado no breakpoint mobile (drawer sempre inicia fechado); os cookies `qion_group_*` de grupos continuam valendo dentro do drawer. Nenhuma mudança server-side.
- **Conformidade:** novo comportamento em `modules/ui.js` (namespace `QiON`, sem inline script), classes/tokens em `sidebar.css`/`tokens.css`, zero mudança de rotas ou `hx-*`. `--touch-target: 44px` já cobre os itens via `pointer: coarse` (achado 4).
- **Aviso de tela desktop:** um partial/banner condicionado por CSS (`display: none` acima do breakpoint), incluído nos templates não adaptados — mecanismo puramente apresentacional.

### 5.2 Autenticação

Impacto mínimo. As três telas (+ Redefinir Senha) já são caixas fluidas centradas (achado 2). Ajustes:

- Reduzir `padding: var(--space-10)` da caixa no breakpoint (hoje consome ~25% da largura de um viewport de 360px).
- Inputs com `font-size: 1rem` (16px) em `≤ 768px` para suprimir o auto-zoom do iOS (achado 12) — ajuste em `forms.css` restrito ao contexto auth ou global no breakpoint (avaliar impacto visual).
- `autocomplete="username"`, `"current-password"`, `"new-password"` nos campos — melhora integração com gerenciadores de senha mobile.
- `aceitar_convite.html` (formulário longo, `auth-tall`) já rola verticalmente — sem mudança estrutural.

### 5.3 Agenda de Atendimentos

- **Default `dia` em mobile sem tocar o backend:** o router mantém `view: Literal[...] = "semana"` (achado 6); no bloco JS do template, quando não houver `view` explícita na URL e `matchMedia('(max-width: 768px)')` casar, `initialView = 'timeGridDay'`. Deep links com `view=` explícita continuam respeitados nos dois contextos.
- **Navegação entre dias:** os botões `prev/next/hoje` do FullCalendar já cumprem o requisito; simplificar a `headerToolbar` no mobile (título + prev/next/hoje; seletor Dia/Semana/Mês pode ser omitido ou reduzido).
- **Painel lateral (mini-cal + legenda):** ocultar em `≤ 768px` (`calendar.css`); a `agenda-layout` vira coluna única. A legenda pode migrar para um elemento colapsável se sentida falta — não essencial na fase inicial.
- **Interações touch:** desabilitar `editable`/`eventStartEditable`/`eventDurationEditable` e `dateClick` em touch (ver D3) — remarcação continua disponível pelo fluxo formal (detalhe → Remarcar), que valida expediente e recalcula fim; drag acidental em touch é risco real de dado clínico alterado sem intenção.
- **`eventClick` → `/atendimento/{id}` (detalhes):** manter. A tela de detalhes se beneficia dos colapsos já existentes de `grid-2/3` e `form-row` (achado 4) — utilizável em modo "best effort", com o aviso de tela desktop até adaptação própria.
- **Header sticky da agenda** (`agenda-sticky-header` com 3 botões): empilhar/encolher botões no breakpoint (`calendar.css`).
- **FullCalendar via CDN** (achado 5): em mobile a dependência de rede é mais sensível e o comentário no próprio template já prevê vendorização. Recomenda-se antecipar a migração para `app/static/vendor/` junto da Fase C (alinha com o PWA/offline).

### 5.4 Conformidade canônica

Toda a adaptação está sujeita à infraestrutura vinculante: `docs/design_system.md` (nova seção "Responsividade" com o breakpoint canônico, regras de drawer e de aviso desktop), `js_architecture.md` (drawer em `modules/ui.js`), `template_architecture.md`, e `check_conformance.py` saída 0 ao fim de cada lote. Sem `style=""` estático nem `<script>` inline novos (desde o item 24.120 não há exceção `js-exempt`: o código da agenda está em `app/static/js/pages/agendamentos-calendario.js`).

### 5.5 Testes

Impacto pequeno: o comportamento server-side não muda (defaults de view permanecem). Testes novos limitam-se a regressão das rotas tocadas e dos templates renderizados, sob os padrões canônicos de pytest (fixtures do `conftest.py`, sem lifespan real). Validação visual mobile é manual/exploratória (DevTools + aparelho real), fora da suíte.

---

## 6. Decisões a confirmar (com recomendação)

| # | Decisão | Recomendação (default) |
|---|---|---|
| **D1** | Mecanismo de restrição das telas complexas em mobile | **Aviso dispensável, sem bloqueio.** RBAC segue sendo a única camada de segurança; a restrição é orientação de UX. Alternativa descartada: bloqueio duro por viewport (cria becos sem saída) |
| **D2** | Renderização da agenda mobile | **Manter FullCalendar com `timeGridDay`** (menor esforço, paridade visual com desktop, zero backend). Alternativa: partial SSR "lista do dia" (a base `agenda-grid` legada existe em `calendar.css:203-240`) — reavaliar apenas se a UX do FullCalendar em telas pequenas se mostrar insuficiente |
| **D3** | Edição na agenda em touch | **Somente visualização + navegação** (drag/resize/dateClick desabilitados em `pointer: coarse`); criação e remarcação continuam pelos fluxos formais. Evita alteração acidental de agendamento clínico |
| **D4** | Incluir **Redefinir Senha** no escopo da Fase A | **Sim** — está no caminho crítico do convite/reset (achado 9); sem ela, o fluxo mobile de primeiro acesso quebra no meio |
| **D5** | Incluir **Selecionar Profissional** no escopo da Fase C | **Sim** — admins/colaboradores com 2+ profissionais não alcançam a agenda sem ela (achado 8); tela simples, esforço P |
| **D6** | Vendorizar FullCalendar junto da Fase C | **Sim** — já previsto no próprio template; remove dependência de CDN num contexto (mobile/PWA) onde ela é mais frágil |

**Revisão de D3 (13/11/2026):** no toque, `dateClick` foi religado (tocar num horário vazio da
Agenda abre o formulário de novo agendamento); arrastar e redimensionar seguem desligados em
`pointer: coarse`. Motivo: nos ensaios de implantação, os usuários precisaram agendar pelo
celular e pelo tablet. Ver `docs/design_system.md`, seção "Agenda em touch".

---

## 7. Riscos e mitigação

| Risco | Mitigação |
|---|---|
| Regressão visual no desktop ao mexer em CSS global (`sidebar.css`, `forms.css`) | Mudanças estritamente dentro de `@media (max-width: 768px)` / `(pointer: coarse)`; `check_ui_conformance.py` + verificação manual desktop por lote |
| FullCalendar com UX pobre em telas < 360px | D2 mantém rota de saída (partial SSR de lista do dia) sem retrabalho de backend |
| Drawer conflitar com cookies de estado da sidebar | Drawer ignora `qion_sidebar_collapsed` no breakpoint; comportamento desktop intocado |
| Expectativa de "app completo" dos usuários após liberar a agenda | Aviso padrão nas telas não adaptadas (D1) + comunicação de que a liberação é gradual |

---

## 8. Conclusão

A proposta é **tecnicamente sólida e de baixo risco**: base única, adaptação responsiva progressiva, PWA já existente como veículo de distribuição e RBAC intocado. O escopo inicial (autenticação + agenda do dia) é o correto, com duas adições de caminho crítico (Redefinir Senha e Selecionar Profissional — D4/D5). O investimento estrutural relevante é único — o shell de navegação (Fase B) — e destrava todas as telas autenticadas futuras.

Confirmadas as decisões D1–D6, o próximo passo é a geração do prompt executável (`docs/prompt_adaptacao_mobile_fase_a.md` em diante), no modelo canônico do projeto, com plano por lotes e critérios de aceite por fase.
