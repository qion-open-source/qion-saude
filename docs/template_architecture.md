# Arquitetura de Templates HTML/Jinja2 do QiON — padrão canônico

Padrão canônico de templates do QiON. É a **fonte de verdade**; a forma executável é
`scripts/check_html_conformance.py` (ver `docs/padroes_canonicos.md`). Documento-alvo: a auditoria
HTML está em andamento (macros já iniciadas em `partials/_macros/ui.html`).

## 1. Princípios

- No QiON o HTML não é camada passiva: os **partials** são a engrenagem das rotas assíncronas do HTMX.
- **Caminhos de template são contratos com o backend** (`templates.TemplateResponse("modulo/x.html")`
  e `{% include %}`). Renomear/mover exige atualizar **todas** as referências e rodar `pytest`.
- Componentizar via **macros**, eliminar boilerplate, manter herança limpa — **sem mover arquivos** quando possível.

## 2. Estrutura

```
app/templates/
  base.html                 # layout global. Blocos: title, extra_head, content, extra_scripts
  <modulo>/*.html           # páginas (estendem base.html)
  identity/{login,setup,aceitar_convite,recuperar_senha,redefinir_senha}.html  # auth STANDALONE (não estendem base)
  documentos/verificar.html  # standalone fora de identity/ — acesso público sem sessão, sem sidebar
  sobre/index.html           # standalone público — avisos da licença, sem sidebar
  erro.html                  # standalone — página de erro do sistema (app/erros.py), também sem sessão
  partials/
    <modulo>/*.html         # fragmentos HTMX por módulo (sem prefixo)
    _macros/ui.html         # macros de UI reutilizáveis
```
Sem contagem fixa de templates e partials (o número muda a cada versão; para contar, `find app/templates -name '*.html'`).
Macros em `partials/_macros/ui.html`
(`page_header(titulo)`, `ativo_badge(valor, ...)`, `status_badge(status, domain)`, `filter_bar(...)`).

Um template filho pode declarar `{% set mobile_ready = True %}` de **nível superior** (fora de
qualquer `{% block %}` — assim o Jinja2 propaga a variável para `base.html`) para sinalizar que a
tela já recebeu adaptação mobile; sem essa declaração, `base.html` renderiza um banner dispensável
"otimizado para desktop". Ver `docs/design_system.md` § "Aviso de tela não adaptada" para a
explicação completa de UX e o snippet do banner.

## 3. Regras canônicas (verificadas por `scripts/check_html_conformance.py`)

- **H1 — Herança e blocos:** toda página (exceto auth standalone) usa `{% extends "base.html" %}` e
  coloca conteúdo apenas em `title`/`extra_head`/`content`/`extra_scripts`. Sem HTML solto fora de bloco.
- **H2 — Partials isolados:** fragmentos HTMX em `partials/<modulo>/`; nenhum fragmento estende `base.html`.
- **H3 — Nomenclatura de partials:** `partials/<modulo>/` com nome descritivo **sem prefixo**
  (`_macros/` é a exceção convencional para o catálogo de macros).
- **H4 — Componentização via macros:** UI repetida e parametrizável vira macro em `partials/_macros/`
  (importada com `{% import %}`). Sem boilerplate duplicado que caiba numa macro (ex.: `page_header`, badges).
- **H5 — Isolamento de assets:** sem `<style>`/`<script>` solto no markup — CSS via `extra_head`/arquivos;
  JS via `extra_scripts` + `static/js/pages/*` (ver `docs/js_architecture.md`).
- **H6 — Reuso de filtros:** usar `app/jinja_filters.py` (`fmt_data`, `sanitize_html`, `fmt_status`, ...)
  em vez de reimplementar formatação/escape no template. Valores de `status` do banco **nunca** devem ser
  exibidos diretamente — usar `{{ item.status | fmt_status('doc') }}` ou a macro
  `{{ ui.status_badge(item.status, 'doc') }}`. Domínios disponíveis: `'doc'`, `'agendamento'`,
  `'mensageria'`. Novos domínios: adicionar a `_STATUS_LABELS` em `jinja_filters.py`.
  **(H6b)** O verificador `scripts/check_html_conformance.py` detecta automaticamente `{{ *.status }}`
  sem `fmt_status`; suprimir exceções legítimas com `{# noqa: H6b #}` na mesma linha.
- **H7 — Acessibilidade estrutural:** `<html lang="pt-br">`; landmarks; `<label for>` por input; `alt`
  em imagens; um `<h1>` por página.
- **H8 — Higiene:** sem código morto/comentado; sem lógica complexa no template (mover ao serviço/contexto).
- **H9 — Favicon obrigatório:** toda página standalone (não estende `base.html`), de `identity/` ou
  de qualquer outro módulo — ex.: `documentos/verificar.html` —, deve ter
  `<link rel="icon" type="image/png" href="/static/img/marca/favicon.png">` no `<head>`. Exceção:
  `documentos/pdf.html`/`pops/pdf.html` (documentos WeasyPrint, nunca abertos como aba). Ver
  `docs/prompt_identidade_visual_qion.md`.
- **H10 — Cache-busting obrigatório:** todo `<link rel="stylesheet">`/`<script src>` que aponte para
  `/static/css/` ou `/static/js/` deve ter `?v={{ _sv }}` (global registrado em `app/jinja_filters.py`,
  disponível em qualquer template renderizado via `make_templates()`). Sem isso, o cache de longa duração
  do nginx em produção (ver `docs/runbook_deploy_producao_beta.md`) pode manter uma versão desatualizada do
  arquivo no navegador do usuário indefinidamente após um deploy. Aplica-se a **qualquer** template com
  `<link>`/`<script>` próprios — `base.html`, páginas standalone (`identity/` ou outro módulo), e
  qualquer página comum que declare `{% block extra_head %}`/`{% block extra_scripts %}`; documentos
  WeasyPrint (`documentos/pdf.html`, `pops/pdf.html`) ficam fora por não serem abertos como aba de
  navegador.
- **H11 — Prevenção de duplo clique/duplo envio:** todo `<button>`, `<form>` ou `<select>` com
  `hx-post=`/`hx-put=` na própria tag deve ter `hx-disabled-elt=` na mesma tag, desabilitando o
  elemento durante a requisição HTMX em andamento. Três padrões, conforme a estrutura:
  - Botão autônomo com `hx-post`/`hx-put` direto (fora de `<form>`): `hx-disabled-elt="this"` no
    próprio `<button>`.
  - `<form>` com `hx-post`/`hx-put` contendo um botão `type="submit"`: `hx-disabled-elt="find
    button[type='submit']"` no `<form>`.
  - `<select>` com `hx-post`/`hx-put` (tipicamente `hx-trigger="change"`): `hx-disabled-elt="this"`
    no próprio `<select>` — mesmo risco de requisições concorrentes de um botão autônomo (trocar a
    seleção duas vezes antes da primeira resposta chegar dispara duas requisições).

  Exceção: `{# noqa: H11 #}` (ou `noqa: H11` na linha) para casos legítimos já cobertos por outro
  mecanismo de bloqueio. `hx-get` fica fora do escopo — busca/paginação já tem indicador próprio
  (P8 de `docs/especificacao_testes_manuais_qion.md`), não é o mesmo risco de duplo envio.

- **H12 — Botão de limpar em campo de busca/autocomplete de seleção única:** todo campo de busca cujo
  texto digitado tem uma seleção persistida por trás (`<input type="hidden">` companion guardando o id
  da entidade escolhida) tem um botão de limpar embutido à direita do input — classes `btn btn-ghost
  btn-sm field-clear-btn`, ícone `<i class="fa-solid fa-eraser">`, `aria-label` descritivo, e
  `data-clear="#{busca-id}, #{hidden-id}"` (hook já existente, sem JS novo). Vale para `type="text"` e
  `type="search"`, com id terminado em `-busca` ou em `-busca-{{ … }}` (laço Jinja). Campos de busca "de
  ação" sem hidden companion no próprio bloco (ex.: "Carregar modelo" em `documentos/editor.html`, cujo
  `modelo-id-selecionado` fica fora do bloco do campo) ficam fora do escopo desta regra. Ver
  `docs/design_system.md` § "Campo de busca/autocomplete (seleção única)". Exceção:
  `{# noqa: H12 -- <motivo> #}` na linha de abertura ou de fechamento da tag `<input>` — para campos de
  busca que, por decisão de produto documentada, não devem ganhar o botão (ex.: um campo que está prestes
  a virar somente-leitura em um prompt já aprovado, mas ainda não executado).

> Fronteiras: `style` inline é do padrão UI/CSS (`design_system.md`); conteúdo `<script>` é do padrão JS
> (`js_architecture.md`). Aqui trata-se de estrutura/herança/macros/acessibilidade estrutural.

### Regras de lista gerenciável — `L1`–`L5` (já vinculantes)

Mesmo nível de `H1`–`H12` acima: `L1`–`L5` já têm verificador ativo em
`scripts/check_html_conformance.py` e já são citadas em `CLAUDE.md` § "Política de Conformidade
Canônica".

- **L1 — Container de lista com `aria-live`:** todo `<div id="...">` que envolve um
  `{% include "partials/**/*lista*.html" %}` tem `aria-live` na própria tag. *(Escopo atual do
  verificador: containers que envolvem um include de partial de lista. Uma generalização para
  qualquer container HTMX-dinâmico — não só listas via include — está no roteiro de
  `docs/analise_regras_validacao_conformidade.md`, Prompt 3/7; não implementar aqui.)*
- **L2 — `<tr>` de linha com id de âncora:** todo `<tr>` gerado dentro de `{% for %}` (ou em
  `linha.html`/`*_linha.html`) tem `id="{slug}-row-{{ obj.id }}"` — ver `docs/design_system.md`
  § "Navegação por âncora e destaque de linha" e `docs/especificacao_crud_lista_gerenciavel.md` §8.
- **L3 — Botão "Limpar" nunca via `onclick`:** complementa `CR1` (que só olha dentro de
  `.search-bar`) — nenhum botão "Limpar" de filtro/busca usa `onclick`, em nenhum contexto.
- **L4 — "← Voltar" com `_anchor=`:** em páginas de registro (`detalhe.html`, `detalhes.html`,
  `form.html`, `ver.html`, `editor.html`, `visualizar.html`, `imprimir.html`), links "← Voltar"
  (href literal) para rotas de listagem com contrato de âncora (`documentos/`, `mensageria/fila`,
  `financeiro/operadoras|categorias|transacoes`, `pops/`, `identity/usuarios/`) incluem `_anchor=`
  — ver `docs/especificacao_crud_lista_gerenciavel.md` §8.
- **L5 — Links de registro com `ret_*` em partial de lista:** em `partials/`, todo link literal
  de registro (`href="/.../{{ obj.id }}..."` ou `href="/.../novo?campo={{ obj.id }}..."`) propaga
  `ret_*` (ver `docs/especificacao_crud_lista_gerenciavel.md` §8.1) em dois casos: (1) na lista
  paginada — partial com o nome canônico de lista gerenciável (`lista.html` ou `linha.html`,
  §7.2/§7.3) ou que inclui `partials/paginacao.html` —, sempre: um partial novo de lista que nunca
  adotou o padrão já é violação (itens 17.10 e 17.42 do Backlog QiON); (2) em outro partial,
  quando algum link irmão no mesmo arquivo já propaga. Partial de outro tipo sem nenhuma adoção
  (aviso, resultado de busca, tabela de anexos) fica fora, assim como o link que abre em nova aba
  (`target="_blank"` na mesma linha da tag). O verificador não cruza router × template: o router
  aceitar e devolver `ret_*` segue na revisão manual.

  Escape hatch de todas: `{# noqa: L1 #}`/`{# noqa: L2 #}`/etc. na linha, para exceções legítimas.

### Regras adicionais — `H14`–`H17` (Prompt 3/7)

Mesmo nível de `H1`–`H12`/`L1`–`L4` acima, salvo `H16` (aviso não-bloqueante).

- **H14 — Comentário HTML nunca guarda código desativado** *(Verificada: `check_h14`)*: dentro de
  `<!-- ... -->` só é permitida prosa (rótulos de seção, explicações). É violação o comentário conter
  uma tag (`</?\w+`), um atributo `hx-*=`/`onclick=`, ou uma diretiva Jinja (`{%`/`{{`) — sinais de
  markup real comentado. Escape hatch: `noqa: H14` dentro do próprio comentário (ex.: um trecho de
  markup citado como exemplo de documentação inline).
- **H15 — retirada (item 24.136):** limitava o que podia ir dentro de `onclick=`/`onchange=`. Desde o item
  24.120, a `J4` (`docs/js_architecture.md`) proíbe qualquer `on*=` nos templates, e a regra ficou sem objeto. O
  número não é reaproveitado.
- **H16 — `hx-indicator` em `<button>`/`<form>`/`<select>` com `hx-post`/`hx-put`**
  *(Aviso não-bloqueante: `check_h16` — ver Diagnóstico do Prompt 3/7 para a razão da classificação;
  `H11` já cobre a parte de segurança — `hx-disabled-elt` — para os mesmos elementos)*: todo elemento
  de mutação HTMX deveria apontar um indicador visual (`hx-indicator="#seletor"`) ativo durante a
  requisição. Classificada como **aviso**, não bloqueante: `H11` (`hx-disabled-elt`, vinculante, 100%
  de cobertura hoje) já garante a proteção contra duplo-envio dos mesmos elementos; `hx-indicator` é
  UX (spinner) e fechá-la exige criar/apontar um elemento indicador real por tela — trabalho de UX
  espalhado por ~20 arquivos, fora do risco de um lote do roteiro. O verificador imprime os casos
  (44 hoje) numa seção "AVISOS (nao bloqueiam o build)", **excluída** da soma que decide o exit code.
  Escape hatch: `noqa: H16` na linha. Documentos WeasyPrint (`documentos/pdf.html`, `pops/pdf.html`)
  ficam fora.
- **H17 — Cache-busting em `<img src="/static/...">`** *(Verificada: `check_h17` — extensão de `H10`
  para `<img>`)*: todo `<img>` apontando para `/static/` deve terminar o `src` com `?v={{ _sv }}`
  (mesmo global usado em `<link>`/`<script>`). `H10` só cobre `<link>`/`<script>` — `STATIC_ASSET_RE`
  não casa `<img>`. Sem isso, o cache de longa duração do nginx em produção pode servir uma versão
  antiga da imagem (logomarca/ícone) indefinidamente após um deploy. Documentos WeasyPrint
  (`documentos/pdf.html`, `pops/pdf.html`) ficam fora (mesma razão de `H10`). Escape hatch:
  `noqa: H17` na linha.
- **H18 — Sem bloco de HTML (≥10 linhas) duplicado entre 2+ templates** *(Verificada: `check_h18`
  — detector de janela deslizante de `scripts/_dup_detect.py`)*: sequência de ≥10 linhas
  consecutivas idênticas (normalizadas por whitespace) entre dois templates distintos, com janelas
  sobrepostas mescladas num span único e janelas majoritariamente em branco ignoradas. Um span só é
  **corrigido** (extraído para `{% include %}`) se for 100% estático — sem nenhuma parte que precise
  de parâmetro (URL de `hx-get`, id, texto, classe opcional). Casos corrigidos: modal "Cadastrar
  Nova Pessoa" (`partials/modal_nova_pessoa.html`) e botões prev/next de paginação
  (`partials/paginacao_prev_next.html`). Duplicação **parametrizada** (a maioria — chips de
  `.filter-bar` por rota, `<tr>` de linha por domínio, formulários com campos compartilhados) não é
  forçada para dentro de um include: recebe `{# noqa: H18 #}` numa linha própria logo acima do
  bloco, **ou** entra na constante `H18_ACK` do verificador (par de arquivos inteiro, mesmo idioma
  de `L2_EXEMPT`/`WEASYPRINT_DOCS`) apontando a regra futura que fará a extração real —
  `H19` (`.filter-bar` como macro), `CR13` (`<tr>` de linha por domínio) ou `CR14` (lógica de filtro
  entre rotas). **`CR13` é coberta por `H18`** (ver `docs/especificacao_crud_lista_gerenciavel.md
  § 12`): não tem verificador próprio.
- **H20 — Sem `<form>` dentro de `<form>`** *(Verificada: `check_h20`)*: o navegador ignora o
  `<form>` interno (os campos vão para o formulário externo e o botão do interno deixa de enviar).
  O verificador expande `{% include "..." %}` com nome literal (recursivo, com guarda de ciclo),
  trata os ramos de `if/elif/else` e `for/else` (dois `<form>` alternativos com um só `</form>` não
  contam) e as macros de `partials/_macros/` que contêm `<form>` (`{{ ui.filter_bar(...) }}` e
  `{% call ui.form_shell(...) %}`); ignora comentários Jinja e HTML e o conteúdo de `<script>`. A
  violação aponta a linha do `<form>` interno, do `include` mais externo que o traz ou da chamada da
  macro. Fora do alcance: `include` por variável e `<form>` inserido por JS (`htmx.ajax`). Origem:
  defeito do item 3.14 do painel WhatsApp (`optin_widget.html` incluído dentro de `form#form-msg`).
  Escape hatch: `noqa: H20` na linha apontada.
- **H21 — Sem `<a>` dentro de `<a>`** e **H22 — Sem `<button>` dentro de `<button>`** *(Verificadas:
  `check_h21`, `check_h22`)*: o navegador fecha o elemento externo ao abrir o interno e o clique cai
  no elemento errado. Mesma expansão e mesmo ponto apontado da H20 (includes literais recursivos,
  ramos de `if/elif/else` e `for/else`, macros de `partials/_macros/` que contêm o elemento). Origem:
  item 3.33 do painel WhatsApp (prevenção; nenhuma ocorrência quando a regra foi criada). Escape
  hatch: `noqa: H21` e `noqa: H22` na linha apontada.
- **H23 — Sem `id` fixo repetido na página montada** *(Verificada: `check_h23`)*: com dois elementos
  de mesmo `id`, `getElementById`, `hx-target="#x"` e `label for=` acham só o primeiro. Junta os
  `id="..."` literais (sem `{{ }}`) da página e dos includes literais (mesma expansão da H20); `id` em
  ramos diferentes do mesmo `if/elif/else` ou `for/else` não colide (`mensageria/fila/form.html` tem
  `form#form-msg` nos dois ramos); `id` fixo no corpo de um `for` repete a cada volta e é violação.
  Ignora o corpo de `{% macro %}`. A violação aponta a segunda ocorrência (ou a que está no `for`).
  Fora do alcance: `base.html` por `extends`, `include` por variável, `id` gerado por macro e HTML
  inserido por JS. Exceção registrada: `pops/pdf.html` (`div#rodape-pdf` repetido por seção, elemento
  corrente do WeasyPrint em `pdf.css`). Origem: item 3.33 do painel WhatsApp. Escape hatch:
  `noqa: H23` na linha apontada.
- **H24 — Lista de sugestões com pai posicionado** *(Verificada: `check_h24`)*: o elemento com a classe
  `dropdown-results` (`position: absolute` em `components.css`) tem a classe `relative` no **pai
  direto**. Com o `relative` só num irmão (por exemplo, no `field-clear-wrap`), a lista se posiciona por
  um bloco maior e sai da área visível. Padrão: `<div class="form-group relative">` com o campo e a
  lista dentro (`documentos/editor.html`). Tags Jinja são ignoradas na análise, mantendo o número da
  linha. Origem: item 24.21 do Backlog QiON (DE-PARA da implantação). Escape hatch: `noqa: H24` na
  linha.
- **H25 — Só o título dentro do `<h1>` do page header** *(Verificada: `check_h25`)*: nome de pessoa,
  selo ou "Título — texto" não entram no `<h1>`; a segunda informação vai em subtítulo, com
  `ui.page_header("Título", subtitulo=...)` ou com a variante `.page-header-quebra` escrita à mão
  (`docs/design_system.md`, "Page header"). Aponta o `<h1>` logo abaixo de `div.page-header` (ou de
  `div.page-header-titulo`) que tenha travessão ou tag HTML fora das tags Jinja, e a chamada de
  `ui.page_header(` cujo primeiro argumento tenha travessão, tag HTML ou outra macro `ui.`. Fora do
  alcance: `<h1>` fora do page header e título montado numa variável antes da chamada. Origem: itens
  1.63 e 1.64 do painel Achados de Uso. Escape hatch: `noqa: H25` na linha apontada.
- **H26 — Template sem BOM UTF-8** *(Verificada: `check_h26`)*: nenhum `.html` de `app/templates/` começa
  com o BOM UTF-8 (bytes `EF BB BF`). O BOM vai para o HTML montado e, numa resposta HTMX, o conteúdo começa
  com `U+FEFF`. Só o início do arquivo conta. Correção: salvar como UTF-8 sem BOM. Origem: item 17.43 do
  Backlog QiON (10 partials de lista). Sem escape hatch.

### Regras propostas (verificador pendente)

- **H19** 🟡 parcial — `.filter-bar` deve reutilizar macro canônico (`ui.filter_bar(...)`) em vez de
  HTML manual repetido. *(Onda 6, `prompt_onda6_backlog_h19_filterbar_lote13`: a macro
  `filter_bar(...)` foi criada em `partials/_macros/ui.html` e o "Bloco A" — 6 templates que formavam
  a clique completa de 15 pares em `H18_ACK` (`agendamentos/index`, `documentos/index`,
  `documentos/lista_pessoa`, `mensageria/fila/index`,
  `partials/pacientes/perfil_clinico/{agendamentos,documentos}`) — foi migrado, removendo os 15 pares
  do `H18_ACK` (37 → 22). O "Bloco B" (12 templates que montam `.filter-bar` com `<select>`, 2º
  intervalo de datas, paginação ou filtros por entidade/ação) não cabe na mesma macro sem trabalho de
  design maior e fica para uma Onda futura. Não foi adicionado checker dedicado: re-inlinar qualquer
  form do Bloco A volta a disparar `H18` contra `ui.html`, e uma regra genérica "`filter-bar` ⇒
  macro" falsaria nos 12 templates do Bloco B ainda não migrados.)*

Roteiro de implementação em `docs/analise_regras_validacao_conformidade.md`: `H14`, `H15`
(redefinida) e `H17` como bloqueantes e `H16` como aviso não-bloqueante fecharam no Prompt 3/7;
`H18` fechou no Prompt 6/7 (detector de duplicação compartilhado); `H19` foi removida do roteiro
de 7 (ver nota acima). A `H15` saiu do verificador em 15/12/2026, coberta pela `J4` (item 24.136).
*(Nota: a proposta original também incluía "H13 — `aria-live` em containers
de conteúdo dinâmico HTMX"; essa regra foi absorvida pela generalização planejada de `L1` acima —
não duplicar como regra própria.)*

## 4. Faça / Não faça

- **Faça:** `{% import "partials/_macros/ui.html" as ui %}` e `{{ ui.page_header("Título") }}`.
- **Faça:** fragmento HTMX novo em `partials/<modulo>/nome.html`.
- **Não faça:** duplicar `.page-header`/badges, `<style>`/`<script>` solto, fragmento estendendo base,
  mover template sem atualizar `TemplateResponse`/`include`.

## 5. Governança

Mudar o padrão = alterar este documento **e** `scripts/check_html_conformance.py` no mesmo commit.
Rodar `python scripts/check_conformance.py --only html` antes de concluir alterações em templates.
