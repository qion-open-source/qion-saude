# Arquitetura JavaScript do QiON — padrão canônico

Padrão canônico de JavaScript do QiON. É a **fonte de verdade**; a forma executável é
`scripts/check_js_conformance.py` (ver `docs/padroes_canonicos.md`). Reflete o estado já
implementado (refator concluído).

## 1. Princípios

- **JavaScript "vanilla" em scripts clássicos.** Sem bundler, npm, TypeScript ou ES Modules
  (`import`/`export`/`type="module"`). Tudo carregado por `<script src>` na ordem do `base.html`,
  com cache-busting `?v={{ _sv }}`.
- **Namespace único `window.QiON`** (Module Pattern), dividido em módulos semânticos — sem poluir o
  escopo global com funções soltas.
- **Compatibilidade com HTMX**: a lógica integra o ciclo de vida do HTMX e é **idempotente** após swaps.
- **Sintaxe ES6+**: `const`/`let` (sem `var`), arrow functions, template literals, desestruturação.
- **Responsabilidade única**: formatação, validação, UI e ciclo HTMX em módulos distintos.

## 2. Estrutura de arquivos e ordem de carga

`qion.js` declara o namespace e **deve carregar primeiro**; os módulos o estendem; `pages/*` são
scripts específicos de tela; a PWA fica isolada.

```
app/static/js/
  qion.js                 # window.QiON = window.QiON || {}   (raiz — 1º)
  modules/
    constants.js          # QiON.constants = { URL_*, ID_ERRO_*, MSG_*, ERRO_ABORT } — strings
                          # compartilhadas entre 2+ módulos/páginas (J14); carrega logo após qion.js
    modelo-form-validacao.js  # QiON.ModeloFormValidacao = { init } — bloqueia submit de #form-modelo
                          # quando o editor Quill (#editor-quill) está vazio; compartilhado entre o
                          # formulário de modelo de Documentos e o de Prontuários
    format.js             # QiON.Format  = { escapeHtml, fmtCpf, fmtCnpj, fmtTelefone }
    ui.js                 # QiON.UI      = { showToast, mensagemErro, abrirModal, fecharModal, setActiveNav,
                          # initAlertDismiss, setCookie } + handler de data-modal-open/data-modal-close
    cadastro-rapido-pessoa.js  # QiON.CadastroRapidoPessoa = { init, ligarEnvio } — abre o modal de cadastro
                          # rápido de pessoa (#modal-nova-pessoa); compartilhado entre Documentos
                          # (editor de documento avulso) e Mensageria (fila de envio)
    editor-imagem.js      # QiON.EditorImagem = { anexar, enviarImagem } — upload de imagem (toolbar/
                          # paste/drop) nos editores Quill; contexto vem de data-contexto-imagem;
                          # muda a imagem de lugar ao arrastar (o Quill 2 bloqueia o arrastar)
    editor-texto.js       # QiON.EditorTexto = { criar, carregar, substituir, acrescentar, html } — editor de
                          # texto (Quill 2): barra única com dicas, entrada do HTML e saída com listas <ul>/<ol>
                          # aninhadas; tamanho (em %) e alinhamento da imagem com vendor/quill-resize-module;
                          # tabela com vendor/quill-table-better (conteúdo entra por updateContents: o
                          # setContents do Quill perde as células)
    filtro-chips.js       # QiON.FiltroChips = { init, limpar } — toggle de chips de status/situação
    forms.js              # QiON.Forms   = { selecionarResponsavel, ... máscaras/CEP }
    validation.js         # QiON.Validation = { validateForm, validarCPF, mascaraCPF, mascaraTelefone,
                          # telefoneValido, mostrarErroCampo, MSG_TELEFONE_INVALIDO }
    htmx.js               # hooks de ciclo de vida (toasts + re-init pós-swap) + scroll/destaque
                           # de linha via ?_anchor= (ver docs/design_system.md § Navegação por
                           # âncora e destaque de linha)
                           # + apaga a cópia do histórico do htmx no localStorage (item 3.43)
    chat-painel.js         # QiON.ChatPainel = { marcarItemAtivo, scrollThreadParaFim } — auto-scroll
                           # e item ativo do painel de conversa (#chat-painel/#chat-thread),
                           # compartilhado entre a página cheia de mensageria/chat e o painel
                           # flutuante global
    acoes.js               # ações das telas por data-acao, data-ao-mudar, data-apos-troca-abrir-modal,
                           # data-poll-visivel e data-tecla-ativar (delegação; a CSP bloqueia código
                           # escrito no HTML, item 24.120; regras na J4)
    envio-anexos.js        # envio de anexos (form com data-envio-anexos): confere o tamanho antes,
                           # mostra o progresso e avisa na tela se o envio não terminar
    mensageria-selecionar-pessoa.js  # QiON.MensageriaFilaForm = { toggleAgendar, selecionarPessoa }
                           # — funções puras de seleção de pessoa/agendamento, compartilhadas entre
                           # /mensageria/fila/form.html e o modal "Nova mensagem" do chat/drawer
    chat-nova-mensagem.js  # fiação do modal "Nova mensagem": seleção de pessoa por delegação,
                           # fechamento pós-envio, limpeza de textarea — compartilhado entre a
                           # página cheia e o painel flutuante
    wapp-drawer.js         # QiON.WappDrawer = { abrirDrawer, fecharDrawer, toggleDrawer,
                           # minimizarParaDrawer } — painel
                           # flutuante global do WhatsApp (#global-drawer, gatilho no rodapé do
                           # sidebar); usa htmx.ajax, por isso carrega depois de htmx.js
    mostrar-senha.js       # botão Mostrar/Ocultar senha (data-mostrar-senha); fora do base.html,
                           # carregado só pelas telas com campo de senha
  offline-cache.js        # PWA — cache offline
  sw.js                   # service worker (escopo raiz) — tratar com cuidado; guarda só páginas
                          # inteiras e /static/, nunca parcial HTMX (item 3.39)
  sw-register.js          # registro do service worker
  pages/                  # scripts por tela, carregados após os módulos; a ordem entre si não
                          # importa, salvo finalizar-atendimento.js, que vem antes de quem chama
                          # finalizarAtendimento
    agendamentos-calendario.js         # calendário da Agenda (FullCalendar) e mini-calendário; no celular, só a visão Dia
    agendamentos-detalhes.js           # detalhe do agendamento: reabrir, remover serviço e anexo, reenviar mensagem, fim
                                        # automático ao remarcar e busca de paciente na conversão
    agendamentos-form.js               # formulário de agendamento: autocomplete de paciente, profissional e operadora, fim
                                        # automático e cadastro rápido de paciente
    agendamentos.js                    # QiON.FiltroChips.init — chips de status/situação da tela de Agendamentos
    alterar-senha.js                   # validação client-side de confirmação de senha (match + mensagens de erro)
    calendario-form.js                 # ajusta campos do formulário de bloqueio/evento da Agenda (cal_atualizarCampos)
    dashboard.js                       # QiON.Dashboard — alternância de abas do Dashboard (switchDashTab)
    documentos-editor.js               # inicializa o Quill do editor de Documentos (QiON.EditorTexto), autocomplete +
                                        # carregar de modelo, validação do form e cadastro rápido de pessoa
    documentos-modelo-form.js          # valida no submit que o editor Quill do Modelo de Documento tem conteúdo
    documentos.js                      # QiON.DocumentosEnvioWapp (envio via WhatsApp) + QiON.FiltroChips da tela de Documentos
    finalizar-atendimento.js           # finalizarAtendimento — conclui o atendimento das telas da ficha; em erro mostra o
                                        # motivo e não sai da tela
    identity-aceitar-convite.js        # máscara e validação de CPF e telefone no aceite de convite
    identity-convites.js               # copiar/enviar mensagem de convite via WhatsApp
    identity-horarios.js               # toggleCamposHorario — liga e desliga os campos de horário de cada dia
    identity-setup.js                  # máscara e validação de CPF, telefone e e-mail no primeiro acesso
    identity-usuarios-credenciais.js   # modal de credenciais — copiar/enviar via WhatsApp
    identity-usuarios-detalhes.js      # confirma geração de nova senha do usuário e abre o modal de credenciais
    implantacao-envio.js               # envio do pacote de implantação em partes, com retomada, finalizar e ida ao DE-PARA
    implantacao-processando.js         # aviso de espera e botão travado enquanto a validação da implantação roda
    importacao.js                      # QiON.Importacao — drag-and-drop de arquivo de importação
    mensageria-fila-detalhe.js         # cancelar mensagem no detalhe da fila
    mensageria-fila-form.js            # fiação do formulário de fila de mensagens (validação, seleção/cadastro rápido de
                                        # pessoa, init do modo editar com agendamento pré-existente)
    mensageria-fila-prefill.js         # pré-preenche pessoa ou número no formulário da fila (depois do DOMContentLoaded)
    mensageria-fila.js                 # QiON.FiltroChips + htmx:configRequest (sincroniza página) + cancelar mensagem da fila
    mensageria-optin.js                # QiON.FiltroChips + conceder/revogar opt-in
    mensageria-templates.js            # excluir template pelo modal (delegação idempotente pós-swap HTMX)
    offline.js                         # fallback offline da PWA — poll do servidor, renderiza agenda/pacientes com QiON.Format
    paciente-anexos.js                 # remoção de anexo direto do paciente via modal (delegação idempotente pós-swap HTMX)
    perfil-clinico-galeria.js          # QiON.GaleriaViewer — visualizador de imagens em tela cheia (aba Galeria)
    perfil-clinico.js                  # alternância de abas (.tab-link) + QiON.FiltroChips das listas de Agendamentos/
                                        # Documentos do Perfil Clínico
    pessoas-tornar-usuario.js          # submit do formulário "Tornar usuário"
    prontuarios-editor.js              # editor da Ficha de Evolução: ação do form, inserir modelo, Quill, salvar e assinar
                                        # por fetch e Finalizar Atendimento
    prontuarios-finalizar.js           # liga o Concluir do modal Finalizar Atendimento (assinar e visualizar) a
                                        # finalizarAtendimento
    prontuarios-lista-agendamento.js   # fichas do agendamento: finalizar atendimento, remover e reabrir ficha
    prontuarios-modelo-form.js         # valida no submit que o editor Quill do Modelo de Prontuário tem conteúdo
    quill-editor.js                    # QiON.EditorTexto — fiação genérica do editor Quill (evento formdata)
    responsaveis.js                    # remoção de responsável via modal (delegação idempotente pós-swap HTMX)
    servico-autocomplete.js            # autocomplete de serviço — busca + formatação de valor (formatarValorBr)
```

Ordem atual no `base.html` (preservar): `qion → constants → modelo-form-validacao → format → ui →
cadastro-rapido-pessoa → editor-imagem → editor-texto → filtro-chips → forms → validation → htmx → acoes →
envio-anexos → chat-painel →
mensageria-selecionar-pessoa → chat-nova-mensagem → wapp-drawer → offline-cache → pages/* →
sw-register`. `constants.js` não depende de nada e serve a todos; `offline.html` (fallback standalone
da PWA) também o carrega logo após `qion.js`. Os módulos
que usam outro
(ex.: `htmx.js` chama `QiON.UI`/`QiON.Forms`; `forms.js` chama `QiON.Format`; `editor-imagem.js` chama
`QiON.UI`; `editor-texto.js` chama `QiON.EditorImagem`; `wapp-drawer.js` chama `htmx.ajax`) devem carregar **depois** de suas dependências.

## 3. Regras canônicas

`J1`–`J4`, `J7`, `J13`, `J14` e `J15` são verificadas por `scripts/check_js_conformance.py` e
**falham o build**.
`J5` e `J6` são sinalizadas como **avisos não-bloqueantes** (não falham o build — decisão de produto,
ver `docs/analise_regras_validacao_conformidade.md`). Nenhuma regra `J1`–`J7` está sem verificador.
Cada bullet abaixo anota, no fim, a checagem que o cobre (`check_jN`, seção X de
`check_js_conformance.py`).

- **J1 — Sem `var`:** usar `const`/`let` (exceto `var(` de CSS dentro de strings).
- **J2 — Sem `<script>` com código nos templates, sem exceção:** o JS vive em `static/js/`; nos
  templates, somente `{% block extra_scripts %}` referenciando arquivos (`pages/*` quando específico).
  Desde o item 24.120 não há mais a exceção `{# js-exempt #}`: a CSP (`app/csp.py`) bloqueia código
  escrito no HTML. Valor do servidor para o JS vai num único
  `<script type="application/json" id="dados-<arquivo>">{{ {…} | tojson }}</script>` logo antes do
  `<script src>`, sempre com `| tojson` (nunca `| safe`), e o `.js` lê com
  `JSON.parse(document.getElementById('dados-<arquivo>').textContent)`. `{% if %}` que antes ficava
  dentro do bloco vira campo booleano nos dados e `if` no `.js`. *(Verificada: `check_j2`, seção B de
  `check_js_conformance.py`; `<script type="application/json">` não conta.)*
- **J3 — Encapsulamento IIFE, não globais soltas:** todo `.js` de `app/static/js/` carrega como
  script clássico e **deve** encapsular seu conteúdo de topo numa IIFE (`(function () { 'use strict';
  … }());` ou `QiON.<Modulo> = (function () { … }());`) — sem isso, `function`/`const`/`let` no
  escopo de topo do arquivo viram globais reais. `QiON.<Modulo>` é para **API pública reutilizável
  entre módulos** (ex.: `QiON.Format`, `QiON.UI`), não é exigência de que toda função privada de um
  `pages/*.js` esteja dentro de um objeto de namespace — funções privadas ao próprio IIFE são
  legítimas, desde que só cruzem a fronteira global via alias explícito (ver J4). Globais só como
  **alias de compatibilidade** explícito para `data-acao`. Exceções por nome: `qion.js` (declara
  a raiz do namespace numa linha só) e `sw.js` (`ServiceWorkerGlobalScope`). Dentro do IIFE de um
  `pages/*.js`, referenciar `QiON.<Modulo>` pode ser feito tanto direto pelo global
  (`QiON.CadastroRapidoPessoa.init()`) quanto via um alias local `const QiON = window.QiON;` no topo
  do arquivo (ex.: `documentos-editor.js`) — ambos resolvem para o mesmo objeto em runtime; nenhum
  dos dois é o idioma exigido, é variação estilística aceita (confirmado em 2026-08-30: 15 dos 19
  arquivos de `pages/*.js` que referenciam `QiON.*` usam o global direto, 4 usam alias local).
  *(Verificada: `check_j3`, seção E de `check_js_conformance.py`.)*
- **J4 — Ações das telas por `data-*`:** desde o item 24.120, `onclick=`, `onchange=` (qualquer
  `on<evento>=`), `hx-on`/`data-hx-on` e filtro `[...]` no `hx-trigger` são **proibidos** nos templates,
  porque a CSP (`app/csp.py`) bloqueia código escrito no HTML (o filtro e o `hx-on` o htmx roda por
  `eval`; `htmx.config.allowEval` fica `false` em `base.html`). As ações vão em atributos `data-*`,
  tratados por delegação em `app/static/js/modules/acoes.js`:
  - `data-acao="nome"`: no clique, chama `window.nome`; `data-acao-args` traz os argumentos em JSON,
    **entre aspas simples** (`data-acao-args='["mensagens"]'`; com valor do servidor,
    `data-acao-args='{{ [p.id] | tojson }}'`); `data-acao-com-elemento` põe o próprio elemento como
    **último** argumento. Sem `data-acao-args`, a função é chamada sem argumentos. Elementos aninhados
    rodam de dentro para fora, como o clique subia pelos `onclick=`;
  - `data-ao-mudar="nome"`: o mesmo no evento `change` (aceita `data-acao-args` e
    `data-acao-com-elemento`);
  - `data-apos-troca-abrir-modal="id"`: depois de um `htmx:afterSwap` no elemento ou num filho, chama
    `abrirModal('id')`;
  - `data-poll-visivel="Ns"`: dispara o evento `pollVisivel` a cada N segundos só com a aba visível
    (o `hx-trigger` do elemento inclui `pollVisivel`); com `data-poll-so-drawer-aberto`, só com o drawer
    de mensagens aberto; resposta HTTP 286 para a repetição, como o `every` do htmx;
  - `data-tecla-ativar`: Enter ou espaço disparam o evento `teclaAtivar` (o `hx-trigger` inclui
    `teclaAtivar`).

  Modal abre e fecha só por `data-modal-open="id"` e `data-modal-close="id"` (handler delegado de
  `app/static/js/modules/ui.js`; no `.modal-overlay`, fecha só no clique no próprio fundo), nunca por
  `data-acao="abrirModal"`/`data-acao="fecharModal"` (item 24.134; guarda em
  `tests/test_modais_mecanismo_unico.py`), nem por listener de clique num `.js` que só chama
  `abrirModal` (item 24.137, mesma guarda). `data-apos-troca-abrir-modal` segue no `acoes.js`, porque
  abre o modal depois da troca do htmx, não no clique.

  Toda função citada em `data-acao`/`data-ao-mudar` precisa de `window.<nome> =` num `.js` de
  `app/static/js/` (alias dentro de bloco `<script>` do template não conta). Única exceção sem alias
  exigido: `print` (nativo, `window.print`). A regra também recusa `javascript:` em endereço (`href`, `src`,
  `action`, `formaction`, `data`), `srcdoc=` (item 24.154) e `javascript:` em `values=`, `to=`, `from=` e `by=`,
  que a animação de SVG põe no `href` de um link (item 24.155). *(Verificada: `check_j4`, seção F de
  `check_js_conformance.py`; guarda também em `tests/test_templates_sem_codigo_no_html.py`.)*
- **J5 — Sem código morto:** função/variável sem referência em `.html`/`hx-*`/`addEventListener`/outro `.js`.
  Verificada como **aviso não-bloqueante** (check D de `check_js_conformance.py` — não falha o build;
  decisão de produto de Augusto, ver `docs/analise_regras_validacao_conformidade.md § 9`).
- **J6 — Idempotência HTMX:** inicializadores (máscaras, modais, alerts) re-executam em
  `htmx:afterSwap`/`htmx:afterSettle` sem duplicar listeners; toasts via `htmx:afterRequest`/`htmx:sendError`.
  *(Aviso não-bloqueante: `check_j6`, seção H de `check_js_conformance.py` — heurística que cobre o
  idioma de guarda por **atributo `data-*`** (`.alert:not([data-alert-init])` + `el.dataset.alertInit`).
  Sinaliza quando uma função nomeada chamada a partir de um listener `afterSwap`/`afterSettle` contém
  `.addEventListener(` sem essa guarda. **Fora do escopo desta checagem:** o padrão de
  guarda a nível de módulo — `if (document._respHandlerReady) return; document._respHandlerReady =
  true;` antes de registrar um único listener delegado em `document`, usado em `responsaveis.js` e
  `paciente-anexos.js` — que é idempotente por outro mecanismo (o próprio `<script src>` vive no
  partial recarregado e se autoprotege contra dupla execução), não uma violação; o aviso simplesmente
  não tenta rastreá-lo.)*
- **J7 — PWA intacta:** ao mover/renomear assets JS, atualizar o precache (`SHELL_ASSETS` em `sw.js`)
  e **incrementar a versão do cache** (`SHELL_V`). Todo path `/static/…` de `SHELL_ASSETS` deve existir
  em disco — `cache.addAll(SHELL_ASSETS)` no evento `install` falha atomicamente e a PWA quebra
  silenciosamente no primeiro deploy se um path faltar. *(Verificada parcialmente: `check_j7`, seção G
  de `check_js_conformance.py` — cobre só a **existência** dos arquivos do precache; entradas fora de
  `/static/` como `/offline` e as `CDN_ASSETS` são ignoradas. **Escopo atual do verificador:** o bump
  de `SHELL_V` ao alterar `SHELL_ASSETS` permanece disciplina manual — é uma checagem temporal/diff,
  fora de um checker de conteúdo estático.)*
- **J13 — Sem função utilitária duplicada entre arquivos:** função nomeada (`function nome(...)` ou
  arrow `const nome = (...) => {}`) cujo texto normalizado (declaração até a `}` do corpo) é idêntico
  em 2+ arquivos `.js` de `app/static/js/` (limiar: ≥5 linhas não-vazias) deve ser extraída para um
  módulo comum e reusada via `QiON.<Modulo>` — nunca copiada. `sw.js` fica de fora (escopo próprio).
  Escape: `// noqa: J13` / `/* noqa: J13 */` na declaração ou no corpo. *(Verificada: `check_j13`,
  seção I de `check_js_conformance.py` — comparação/agrupamento via `scripts/_dup_detect.py`.)*
- **J14 — Sem constante (string) duplicada entre arquivos:** string literal repetida idêntica em 2+
  arquivos `.js` de `app/static/js/` deve residir em `QiON.constants` (`modules/constants.js`) e ser
  referenciada de lá — nunca copiada. O verificador é POSITIVO (só quatro categorias, para não
  afogar o sinal em plumbing de DOM): `url` (rota/URL absoluta), `erro-js` (`AbortError`/`<Nome>Error`),
  `id-erro` (`erro-conteudo`/`erro-pessoa`) e `msg` (frase ao usuário: tem espaço, começa com letra,
  termina em `.!?`, sem `<`, ≥12 chars). "Chaves de storage" não têm ocorrência no projeto (sem
  `localStorage`/`sessionStorage`). `sw.js` fica de fora. Escape: `// noqa: J14` na linha.
  *(Verificada: `check_j14`, seção J de `check_js_conformance.py` — agrupamento via
  `scripts/_dup_detect.py`.)*
- **J15 — Erro de `fetch()` sempre mostrado com o motivo:** resposta com `resp.ok` falso mostra o
  motivo do servidor num aviso (`QiON.UI.showToast(await QiON.UI.mensagemErro(resp, padrao), 'error')`)
  e não sai da tela; nunca `alert()` e nunca navegar para `resp.url` sem olhar `resp.ok` (num erro o
  navegador abre por GET a URL do POST e mostra `{"detail":"Method Not Allowed"}`). Também nunca sair com
  `return` quando `resp.ok` é falso sem mostrar o motivo (aviso com `QiON.UI.mensagemErro` ou o campo `erro`
  do JSON na tela); a busca que roda enquanto se digita pode devolver a lista vazia, com `noqa: J15` (item
  1.17 do painel "Backlog Aprendizado Coevolutivo"). Nunca ler `.json()` sem olhar `resp.ok` (`.then(r =>
  r.json())`, ou `r.ok ? r.json() : []` sem `noqa: J15`): num erro `{"detail"}` a tela mostrava sucesso; numa
  ação, `resp.redirected` também é erro (a sessão vencida devolve a tela de login). Nunca `.catch(() => {})`
  vazio sem `noqa: J15` e o motivo (item 1.41 do mesmo painel). Nunca pôr na tela o `.text()` da resposta
  sem olhar `resp.ok` e `resp.redirected` (`container.innerHTML = await resp.text()`): num erro a área
  mostrava o JSON cru `{"detail"}`, e com a sessão vencida a tela de login (item 1.44 do mesmo painel).
  `QiON.UI.mensagemErro` (`modules/ui.js`) lê `{"erro"}`/`{"detail"}` do JSON, depois o
  `X-Toast-Error`, depois o texto padrão. O "Finalizar Atendimento" das telas da ficha usa
  `pages/finalizar-atendimento.js`. Escape: `noqa: J15` na linha. *(Verificada: `check_j15`, seção K
  de `check_js_conformance.py`, em `app/static/js/` (sem `sw.js`) e `app/templates/`.)*

### Regras propostas (verificador pendente)

- **J9** — proibido `eval`/`innerHTML` com dado não sanitizado; usar `textContent` ou escape.
- **J10** — listeners adicionados em `htmx:afterSwap` usam `data-init`/`dataset.initialized` para
  evitar duplicação.
- **J11** — erros de rede/HTTP tratados com `QiON.toast(message, 'error')`, nunca silenciosos.
- **J12** — buscas por digitação com debounce (≥300ms) via `QiON.utils.debounce`.

*(Nota: a proposta original também incluía "J8 —
nenhum atributo `on*` em elementos HTML"; essa regra foi para o domínio HTML, como `H15`, e saiu de lá no
item 24.136. Desde o item 24.120, a `J4` proíbe qualquer atributo `on*` nos templates.)*

## 4. Faça / Não faça

- **Faça:** `QiON.UI.showToast(...)`, `QiON.Format.fmtCpf(...)`; novos comportamentos de tela em `pages/`.
- **Faça:** ao expor algo para `data-acao`, adicionar `window.minhaFn = QiON.X.minhaFn` no módulo.
- **Não faça:** `var`, `<script>` com código em template, `onclick=`/`onchange=`/`hx-on`/filtro no `hx-trigger`, função utilitária duplicada, `import/export`,
  cor fixa no `.js` (usar classe CSS com token; guarda em `tests/test_js_sem_cor_fixa.py`, menos o `sw.js`),
  novo framework/bundler, lógica de negócio dentro de função de DOM.

## 5. Governança

Mudar o padrão = alterar este documento **e** `scripts/check_js_conformance.py` no mesmo commit.
Rodar `python scripts/check_conformance.py --only js` antes de concluir qualquer alteração de `.js`/template.
