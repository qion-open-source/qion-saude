# Design System — QiON

Referência viva do sistema de design do QiON. Toda regra aqui tem um porquê; leia antes de criar estilos novos.

---

## Sumário

1. [Arquitetura CSS](#arquitetura-css)
2. [Tokens e escalas](#tokens-e-escalas)
3. [Componentes](#componentes)
   - [Botão (`.btn`)](#botão-btn)
   - [Card (`.card`)](#card-card)
   - [Modal](#modal)
   - [Badge e status](#badge-e-status)
   - [Alert](#alert)
   - [Aviso de possível cadastro duplicado](#aviso-de-possível-cadastro-duplicado)
4. [Padrões de layout](#padrões-de-layout)
   - [Page header](#page-header)
   - [Barra de filtros](#barra-de-filtros)
   - [Cabeçalho de seção](#cabeçalho-de-seção)
   - [Tabelas](#tabelas)
   - [Navegação por âncora e destaque de linha](#navegação-por-âncora-e-destaque-de-linha)
   - [Formulários](#formulários)
5. [Utilitários](#utilitários)
6. [Convenção de ordem de botões](#convenção-de-ordem-de-botões)
7. [Acessibilidade](#acessibilidade)
8. [Responsividade](#responsividade)
9. [Faça / Não faça](#faça--não-faça)

---

## Arquitetura CSS

Arquivos CSS carregados **globalmente** em `base.html`, nesta ordem:

| Arquivo | Responsabilidade |
|---|---|
| `tokens.css` | Variáveis CSS (`--color-*`, `--space-*`, `--text-*`, etc.) — **fonte única de verdade** |
| `components.css` | `.btn`, `.card`, `.modal-overlay`, `.modal-box`, `.numero-compartilhado` |
| `layout.css` | `.page-header`, `.section-header`, `.filter-bar`, `.badge`, `.alert`, grids |
| `forms.css` | Inputs, selects, textareas, `.form-row`, `.form-actions` |
| `tables.css` | `.table`, `.search-bar`, `.status-badge`, `.paginacao`, `.btn-pag`, `.row-highlight` |
| `utilities.css` | Classes utilitárias de uso geral (flex, gap, margem, display) |
| `sidebar.css` | `#sidebar`, drawer mobile off-canvas, top bar mobile |
| `mensageria.css` | `.status-*`/bolhas de mensagem — global porque o painel flutuante e o chat de página cheia reaproveitam as mesmas classes |
| `mensageria-chat.css` | `.chat-*` — layout de duas colunas e bolhas de mensagem estilo WhatsApp Web. Global (não por `extra_head`) porque o painel flutuante (`#global-drawer`, abaixo) reaproveita as mesmas classes e pode abrir em qualquer página |
| `wapp-drawer.css` | `#global-drawer` — painel flutuante global do WhatsApp e o gatilho `#btn-wapp-drawer` no rodapé do sidebar |

Arquivos carregados **por página** via `extra_head` (regra local a uma tela específica):

| Arquivo | Quando usar |
|---|---|
| `calendar.css` | Páginas de agenda (FullCalendar + legenda + animações) |
| `galeria-viewer.css` | Visualizador de imagens em tela cheia da aba Galeria (Perfil Clínico) |
| `auth.css` | Páginas auth standalone (login, setup, recuperar/redefinir senha) |
| `dashboard.css` | Dashboard (cards de período, skeleton de carregamento) |
| `importacao.css` | Telas de importação (dropzone, preview, resultado) |

**Regra:** nunca escrever `<style>` inline em template. Se uma regra é local a uma página, criar um arquivo dedicado em `static/css/` e carregá-lo via `extra_head`; se precisa aparecer em qualquer página (chrome global, como o drawer), carregar em `base.html`.

---

## Tokens e escalas

Todos os valores estão em `app/static/css/tokens.css`. **Não use valores brutos** (ex.: `#2563eb`, `1rem`, `6px`) — use sempre o token correspondente.

### Cores semânticas

```css
--color-bg           /* fundo da página: #f0f2f5 */
--color-surface      /* fundo de cards/inputs: #ffffff */
--color-primary      /* azul principal: #2563eb */
--color-success      /* verde: #16a34a */
--color-danger       /* vermelho: #dc2626 */
--color-text         /* texto padrão: #1e293b */
--color-muted        /* texto secundário: #5f6f86 */
--color-border       /* bordas: #e2e8f0 */
--color-secondary    /* cinza claro (bg de btn-secondary/hover): #f1f5f9 */
--color-secondary-fg /* texto sobre secondary: #1e293b */
--color-nav-bg       /* sidebar escuro: #1A1A1A */
--color-row-highlight /* destaque temporário de linha (retorno via _anchor): #fef9c3 */
```

### Espaçamento (base 4 px)

| Token | Valor | Uso típico |
|---|---|---|
| `--space-1` | 0.25 rem / 4 px | gap entre ícone e label, margem mínima |
| `--space-2` | 0.5 rem / 8 px | gap entre botões, padding interno pequeno |
| `--space-3` | 0.75 rem / 12 px | gap padrão, `section-header` margin-bottom |
| `--space-4` | 1 rem / 16 px | `margin-bottom` de cards e seções |
| `--space-5` | 1.25 rem / 20 px | `margin-bottom` de parágrafos em modal |
| `--space-6` | 1.5 rem / 24 px | padding de cards, `margin-top` de seção |
| `--space-8` | 2 rem / 32 px | espaçamento amplo entre blocos |

### Tipografia

| Token | Valor | Uso |
|---|---|---|
| `--text-xs` | 0.70 rem / ~11 px | legendas do mini-calendário |
| `--text-sm` | 0.75 rem / 12 px | badges, hints, `filter-label`, cabeçalhos de tabela |
| `--text-base` | 0.875 rem / 14 px | body, botões, inputs, labels |
| `--text-md` | 1 rem / 16 px | `section-title` |
| `--text-lg` | 1.1 rem / ~18 px | títulos de modal (`h3`) |
| `--text-xl` | 1.4 rem / ~22 px | `page-header h1` |
| `--fw-medium` | 500 | botões, labels |
| `--fw-semibold` | 600 | títulos, cabeçalhos de tabela |

### Altura de controle (inputs e botões compartilham)

| Token | Valor | Uso |
|---|---|---|
| `--control-h-sm` | 1.75 rem / 28 px | `.btn-sm` (botões em linhas de tabela) |
| `--control-h-md` | 2.25 rem / 36 px | `.btn` padrão, inputs |
| `--control-h-lg` | 2.75 rem / 44 px | `.btn-lg`; também é o mínimo para alvos de toque mobile |

### Forma

```css
--radius  /* 6px — raio padrão de cards, botões, inputs */
--shadow  /* 0 1px 3px rgba(0,0,0,.08) — sombra de cards */
--font    /* -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif */
```

---

## Componentes

### Botão (`.btn`)

**Variantes canônicas** — use apenas estas; não crie `btn-*` novas:

| Classe | Aparência | Uso |
|---|---|---|
| `.btn.btn-primary` | Azul sólido, texto branco | Ação principal da página |
| `.btn.btn-success` | Verde sólido, texto branco | Confirmação, concessão |
| `.btn.btn-danger` | Vermelho sólido, texto branco | Exclusão, revogação |
| `.btn.btn-secondary` | Cinza claro (`#f1f5f9`), texto escuro | Ação secundária sólida |
| `.btn.btn-ghost` | Transparente com borda, texto escuro | Ação terciária, Voltar, Cancelar |

**Tamanhos:**

| Classe | Altura | `min-width` | Uso |
|---|---|---|---|
| `.btn-sm` | 28 px (44 px em touch) | 72 px | Botões inline em linhas de tabela |
| `.btn` | 36 px (44 px em touch) | 96 px | Padrão — `.form-actions`, `.page-actions` |
| `.btn-lg` | 44 px | 120 px | CTAs de destaque, páginas de autenticação |

**Modificador de largura:**

```html
<button class="btn btn-primary btn-block">Salvar</button>
```

`.btn-block` expande para 100% da largura do contêiner (usado em formulários auth standalone).

**Markup básico — `<button>` e `<a>` são intercambiáveis:**

```jinja
{# Ação primária #}
<button type="submit" class="btn btn-primary">Salvar</button>

{# Link como botão #}
<a href="/documentos/{{ doc.id }}" class="btn btn-primary">Assinar</a>

{# Botão pequeno em tabela #}
<a href="/pessoas/{{ p.id }}/editar" class="btn btn-ghost btn-sm">Editar</a>

{# Botão desabilitado #}
<button class="btn btn-primary" disabled>Enviando…</button>
```

**Estados implementados:** `:hover` (brightness), `:active`, `:focus-visible` (outline azul 3px), `:disabled` (opacidade 50%, `cursor: not-allowed`).

---

### Card (`.card`)

Contêiner branco com sombra. **Não aninha cards**.

```jinja
<div class="card">
    {# conteúdo #}
</div>

{# Card com margem superior (após outro card) #}
<div class="card mt-4">
    {# conteúdo #}
</div>
```

---

### Modal

Dois elementos obrigatórios: `.modal-overlay` (fundo escurecido, controla visibilidade) e `.modal-box` (caixa branca).

**Padrão de abertura/fechamento via `data-*` (sem `onclick` inline):**

```jinja
{# Botão que abre #}
<button class="btn btn-ghost" data-modal-open="modal-confirmar">Excluir</button>

{# Estrutura do modal #}
<div id="modal-confirmar" class="modal-overlay" style="display:none"
     data-modal-close="modal-confirmar">
    <div class="modal-box">
        <h3>Confirmar exclusão</h3>
        <p>Esta ação não pode ser desfeita.</p>
        <div class="modal-actions">
            <button class="btn btn-ghost" data-modal-close="modal-confirmar">Cancelar</button>
            <button class="btn btn-danger" id="btn-confirmar-excluir">Excluir</button>
        </div>
    </div>
</div>
```

O handler delegado em `app/static/js/modules/ui.js` faz:
- `[data-modal-open="id"]` → chama `abrirModal(id)`
- `[data-modal-close="id"]` → chama `fecharModal(id)`; em overlays, só fecha se clicar no próprio overlay (não no `.modal-box`)

Este é o único mecanismo de modal nos templates (item 24.134): `data-acao` não chama `abrirModal`/`fecharModal`. Para modais com lógica adicional (confirmar ação assíncrona etc.), usar `addEventListener` no `.js` da tela (`app/static/js/pages/`) e chamar `abrirModal`/`fecharModal` diretamente.

**Modal de card com largura fixa** (alternativa ao `.modal-box` para formulários):

```jinja
<div id="modal-xyz" class="modal-overlay" style="display:none"
     data-modal-close="modal-xyz">
    <div class="card" style="width:420px; max-width:95vw;">
        {# formulário dentro do card #}
    </div>
</div>
```

---

### Badge e status

**`.badge`** — rótulo inline pequeno (arredondado) para estado geral:

```jinja
<span class="badge badge-success">ativo</span>
<span class="badge badge-warning">revogado</span>
<span class="badge badge-danger">erro</span>
<span class="badge badge-info">pendente</span>
<span class="badge badge-muted">sem registro</span>
```

**Selo de situação nos cartões de Configurações** — cada cartão de `/identity/configuracoes` mostra, abaixo do
título, um `.badge` com a situação do cadastro. A regra fica em `app/services/configuracoes_situacao.py`, nunca no
template, e o que falta vai logo abaixo do selo, em `<small class="d-block text-muted text-sm">`:

| Classe | Rótulos |
|---|---|
| `badge-success` | Completo, Configurado, Válido |
| `badge-warning` | Incompleto (com "Falta: …"), Vence em N dias |
| `badge-danger` | Inválido, Vencido |
| `badge-muted` | Não configurado, Não cadastrada, Não instalado |

"Inválido" usa só o que se sabe sem chamar o provedor (chave que não decifra, campo obrigatório vazio); o teste
real fica no botão de teste da própria tela. O complemento do endereço não conta, e a logomarca só conta no
Perfil do administrador, porque o cabeçalho dos documentos usa a dele.

**`.status-badge`** — variante de tabela para status de agendamentos e documentos. Usar com modificador específico do domínio:

```jinja
{# Agendamentos (cor derivada via color-mix) #}
<span class="status-badge status-{{ agendamento.status }}">
    {{ agendamento.status | replace("_", " ") | title }}
</span>

{# Documentos #}
<span class="status-badge status-rascunho">Rascunho</span>
<span class="status-badge status-assinado">Assinado</span>
```

Status de agendamento disponíveis: `agendado`, `confirmado`, `em_espera`, `em_atendimento`, `concluido`, `faltou`, `remarcado`, `desmarcado`, `cancelado`.

**Status de mensageria** — `mensageria.css` já é carregado globalmente em `base.html` — não incluir via `extra_head`.

```jinja
<span class="status-badge status-enviado">Enviado</span>
<span class="status-badge situacao-ativo">Ativo</span>
```

---

### Alert

Gerado pelo servidor via template e automaticamente inicializado por `initAlertDismiss` (`app/static/js/modules/ui.js`) (adiciona botão ✕ e auto-dismiss para `alert-success` após 2 s). Com `data-alert-fixo`, o `alert-success` fica até o usuário fechar (resumo da mesclagem, item 3.20).

```jinja
{% if erro %}
<div class="alert alert-error">{{ erro }}</div>
{% endif %}

{% if request.query_params.get('ok') %}
<div class="alert alert-success">Salvo com sucesso.</div>
{% endif %}
```

---

### Campo de busca/autocomplete (seleção única)

Todo campo de busca/autocomplete de seleção única (texto digitável + `<input type="hidden">` que
guarda o id da entidade selecionada) tem um botão de limpar embutido à direita do input, com:

- Classes: `btn btn-ghost btn-sm field-clear-btn` (reaproveita a composição já usada em botões
  `data-clear` existentes — `.btn.btn-ghost` com ou sem `.btn-sm` — mais o modificador
  `field-clear-btn`, responsável só pelo posicionamento embutido).
- Ícone: `<i class="fa-solid fa-eraser"></i>` — nunca texto "×"/"x". Font Awesome 6.7.2 já carregado
  globalmente em `base.html`.
- `aria-label` descritivo (ex.: `"Limpar paciente"`, `"Limpar profissional responsável"`).
- Atributo `data-clear="#{id-do-busca}, #{id-do-hidden}"` — reaproveita o hook JS canônico já
  existente em `app/static/js/modules/forms.js`; usa o mesmo hook `data-clear` de `app/static/js/
  modules/forms.js` já documentado em § Barra de filtros — nenhum JS novo é necessário.
- Posicionamento: **dentro** de um wrapper `<div class="field-clear-wrap">` que envolve **só** a tag
  `<input>` (não o label, não o hidden, não o painel de sugestões/resultados) — o botão fica logo
  depois do input, dentro da mesma div. CSS (`components.css`) posiciona o botão em
  `position: absolute` ancorado nesse wrapper, verticalmente centralizado no input, e adiciona
  `padding-right` ao input para o texto digitado nunca ficar por baixo do ícone.

Editar o texto depois de escolher apaga a escolha:

- O input de texto declara `data-escolha-id="#{id-do-hidden}"`; `forms.js` apaga o id na digitação e,
  se o hidden tiver `hx-get`, dispara o `change` dele para a tela dependente se atualizar.
- O campo de pessoa já cadastrada (`#pessoa-existente-busca`, com o id em `#pessoa-existente-id`)
  segue com a regra própria em `forms.js`; no paciente, a seção `#secao-nova-pessoa` volta com os
  campos obrigatórios, também depois do botão de limpar.
- Os campos de pessoa da mensagem (fila e chat) limpam também o número de destino, o consentimento e
  os resultados (`mensageria-fila-form.js` e `chat-nova-mensagem.js`).

Nos campos de pessoa de convite, paciente novo, responsável, documento e mensagem, o servidor recusa
o id cujo texto da busca não comece pelo nome da pessoa (itens 3.7 e 3.13 do painel "Backlog Achados
de Uso"). Num formulário que grava, campos de busca de tipos diferentes não repetem o `name` (o de
profissional responsável é `q_profissional`). A regra não vale para os campos de sugestão das
barras de filtro, que reaproveitam `name="q"` pela regra de colisão de `name` em `.filter-bar`
(CR7, abaixo), nem para linhas repetidas do mesmo campo, como no mapeamento de usuários da
implantação, em que a rota não lê o `q` (item 3.24 do painel "Backlog Achados de Uso").

A busca dos campos de pessoa (`/pessoas/buscar-pessoa`) vai por `POST`, com `hx-params="q"`: o
texto digitado pode ser um CPF e não vai para a URL, o log de acesso nem o cache do service
worker (item 3.38 do painel "Backlog Achados de Uso").

Telefone, e-mail e CPF não vão na URL, que fica no log de acesso do servidor. As telas do WhatsApp
mandam o telefone no corpo do pedido (`hx-post` com `hx-vals`): abrir a conversa e a atualização de
30 s (`POST /mensageria/chat/conversa`), "Nova mensagem" de uma conversa
(`POST /mensageria/chat/nova-mensagem/abrir`), "Salvar contato" e "Vincular a cadastro existente"
(`POST /mensageria/chat/salvar-contato/abrir` e `POST /mensageria/chat/vincular-contato/abrir`). Os
links de página inteira levam o id da mensagem recebida, e o servidor busca o telefone
(`/pacientes/novo?mensagem_recebida_id=` e `/mensageria/fila/nova?mensagem_recebida_id=`). O link do
código de senha não leva o e-mail: a pessoa digita. As buscas dos campos de escolha vão por `POST`
(`/pessoas/buscar-pessoa`, `/pessoas/{id}/mesclar/buscar`, `/mensageria/chat/vincular-contato/buscar`
e `/atendimento/pacientes/buscar`); só a busca das listas fica na URL, para o voltar e o F5 guardarem
o filtro. O guarda é `tests/routers/test_dados_pessoais_fora_da_url.py` (itens 3.45 e 3.46 do painel
"Backlog Achados de Uso").

Campos de busca "de ação" sem hidden companion no próprio bloco (ex.: "Carregar modelo" em
`documentos/editor.html`, que só dispara uma ação; o `modelo-id-selecionado` desse template fica fora
do bloco do campo) ficam fora do escopo deste padrão — não há nada para limpar além de reescrever a
busca.

```jinja
<div class="form-group" id="bloco-x">
    <label class="required" for="x-busca">X</label>
    <div class="field-clear-wrap">
        <input type="text" id="x-busca" placeholder="Buscar por…" autocomplete="off"
            value="{{ x_nome_inicial | default('') }}">
        <button type="button" class="btn btn-ghost btn-sm field-clear-btn"
                data-clear="#x-busca, #x_id" aria-label="Limpar X">
            <i class="fa-solid fa-eraser"></i>
        </button>
    </div>
    <input type="hidden" name="x_id" id="x_id" value="{{ dados.x_id | default('') }}">
    <div id="x-sugestoes" class="relative"></div>
    <span class="error-msg"></span>
</div>
```

Em campos de barra de filtro (`.filter-bar-group`), o mesmo princípio, substituindo `.form-group` por
`.filter-bar-group` e `<label>`/`.error-msg` pelos equivalentes já usados naquele contexto
(`.filter-label`).

---

### Aviso de possível cadastro duplicado

Parcial único: `partials/pessoas/aviso_duplicidade.html`, servido por `POST /pessoas/possiveis-duplicadas` e incluído
no formulário devolvido pelo envio recusado. A busca é de `app/services/pessoas_duplicidade.py`. Os campos vão no
corpo do pedido, com `hx-params` limitado aos que a rota lê, para CPF, e-mail e telefone não irem para a URL, o log
de acesso nem o cache do service worker (item 3.9 do painel "Backlog Achados de Uso").

**Onde aparece** (enquanto a pessoa digita): nova pessoa, novo paciente (seção de pessoa nova), convite de usuário
(por e-mail e telefone) e modal "Salvar contato" do WhatsApp (nome e número). Telas de edição não têm o aviso. Os
cadastros rápidos em modal (pessoa em Documentos e Mensageria, paciente no agendamento) mostram a lista só no envio.

**Critérios.** Nome comparado sem acento, em minúsculas, com os espaços reduzidos a um; não há semelhança fonética.

| Força | Motivo |
|---|---|
| Forte | mesmo CPF; mesmo e-mail; mesmo nome e mesma data de nascimento |
| Médio | mesmo nome sem data de nascimento num dos dois lados; mesmo telefone e mesmo primeiro nome; sem nome no formulário (convite), mesmo telefone |

Nome igual com datas de nascimento diferentes não conta como motivo (homônimos). Só cadastros ativos; no máximo 10,
os fortes primeiro.

**No envio:**

- candidato forte, sem CPF igual: não grava (422 no formulário, 409 no modal) e oferece "É outra pessoa — cadastrar
  mesmo assim", que reenvia com `confirmar_nova=1`;
- candidato só médio: grava;
- CPF igual: nunca grava, nem com `confirmar_nova=1`, e não há botão de confirmação (o banco tem `UNIQUE(cpf)`).

No formulário completo, o botão de confirmação fica **depois** de "Salvar" no HTML: o primeiro botão de envio é o que
o Enter aciona, e a confirmação nunca pode ser acionada sem querer.

**Nunca mostrar** CPF, e-mail nem telefone da outra pessoa, nem na tela, nem na resposta JSON. O aviso mostra nome,
data de nascimento, papéis (paciente, usuário, responsável) e o motivo.

**Visual:** `card card-warning` com `role="status"`. Não usar `.alert`: ela tem altura máxima e cortaria a lista.

---

## Padrões de layout

### Page header

Cabeçalho de página com título à esquerda e ações à direita.

```jinja
<div class="page-header">
    <h1>Documentos</h1>
    <div class="page-actions">
        <a href="/documentos/novo" class="btn btn-primary">+ Novo documento</a>
    </div>
</div>
```

`<form>` dentro de `.page-actions` tem `display: contents` automaticamente — não cria caixa de bloco própria, integrando-se ao flex da barra.

#### Variante com subtítulo (`.page-header-quebra`)

Quando o cabeçalho precisa de uma segunda informação (por exemplo, o nome do paciente nas telas da Ficha de Evolução), ela vai numa linha própria, abaixo do título, e nunca dentro do `<h1>`. O título e o subtítulo ficam numa linha cada; se não houver espaço para eles e para as ações na mesma linha, as ações descem para a linha de baixo, alinhadas à direita (no celular, à esquerda). A mesma variante serve ao cabeçalho com muitas ações e sem
subtítulo (`ui.page_header(titulo, quebra=true)`, como o da tela do paciente): as ações descem e quebram de
linha em vez de passar da largura da tela.

```jinja
<div class="page-header page-header-quebra">
    <div class="page-header-titulo">
        <h1>Ficha de Evolução</h1>
        <p class="page-header-subtitulo">{{ agendamento.paciente_nome }}</p>
    </div>
    <div class="page-actions">
        <a href="/atendimento/{{ agendamento.id }}" class="btn btn-ghost">← Voltar</a>
    </div>
</div>
```

Com a macro, o mesmo cabeçalho sai de `ui.page_header` com o parâmetro `subtitulo` (texto comum é
escapado; o selo de uma macro, como `ui.ativo_badge`, entra como HTML):

```jinja
{% call ui.page_header("Dados Profissionais", subtitulo=usuario.nome_completo) %}
    <a href="/identity/usuarios/" class="btn btn-ghost">← Voltar</a>
{% endcall %}
```

A regra é verificada pela `H25` de `scripts/check_html_conformance.py` (`docs/template_architecture.md`).

---

### Barra de filtros

Padrão para formulários de busca/filtro com múltiplos controles.

> **Regra normativa — exclusividade da `.search-bar` (vinculante, verificada por CR4 em
> `check_html_conformance.py`):** a `.search-bar` comporta **exatamente um** controle de
> entrada: o `input#busca` (`type="search"`), acompanhado apenas do `.htmx-indicator` e do
> botão "Limpar" (`data-clear`). O CSS dela (`tables.css`) estiliza somente `input` —
> `<select>`, `<input type="date">` ou um segundo campo qualquer ficam **sem regra de layout**
> e quebram visualmente. A partir de **dois** controles (ou qualquer controle que não seja o
> input de busca), a lista **deve** usar `.filter-bar` com um `.filter-bar-group` +
> `.filter-label` por controle, em `<form id="form-filtros-{dominio}">` **separado** de
> qualquer form de ação da página (impressão, lote etc.), com `hx-include` apontando para o
> próprio form e "Limpar" (`data-clear`) cobrindo **todos** os campos do form.
> Referência de implementação: `app/templates/documentos/index.html`.

```jinja
<form id="form-filtros" class="filter-bar"
      hx-get="/documentos/buscar" hx-target="#lista" hx-trigger="change">
    <div class="filter-bar-group">
        <label class="filter-label">Tipo</label>
        <select name="tipo">
            <option value="">Todos</option>
            ...
        </select>
    </div>
    <div class="filter-bar-group">
        <label class="filter-label">Status</label>
        <select name="status">...</select>
    </div>
    <button type="submit" class="btn btn-secondary self-end">Buscar</button>
</form>
```

> **Regra normativa — selects dinâmicos usam busca-por-digitação, não `<select>` (vinculante,
> verificada por CR5 em `check_html_conformance.py`):** dentro de uma `.filter-bar`, todo `<select>`
> cujas `<option>`s são geradas por um loop Jinja (`{% for %}`) sobre uma variável de contexto — o
> conjunto de valores vem de uma consulta ao banco em tempo de request (com ou sem tela própria de
> CRUD para gerenciá-lo) e pode crescer sem aviso prévio — não deve mais existir como `<select>`:
> deve ser reescrito no padrão de busca-por-digitação (typeahead) abaixo. A biblioteca TomSelect
> nunca existiu no projeto, e `data-tomselect` **não é** um escape hatch válido para CR5. Selects com
> `<option>`s literais (hardcoded, sem loop) nunca são alvo da regra — a ausência de loop já é evidência estrutural de
> enum fixo. Exceção: quando o loop itera sobre uma constante Python definida em código (não uma
> consulta ao banco), a linha do `<select>` recebe `{# noqa: CR5 -- <motivo> #}` e permanece como
> `<select>` nativo — comportamento inalterado. Referência real em produção:
> `app/templates/pops/index.html` (campos "Categoria" e "Órgão regulador").

```jinja
{# Enum fixo -- constante Python, só muda com deploy: continua <select> nativo #}
<select name="acao"> {# noqa: CR5 -- enum fixo em _ACOES_AUDITORIA, não é consulta ao banco #}
    {% for a in acoes %}
    <option value="{{ a }}">{{ a }}</option>
    {% endfor %}
</select>

{# Dinâmico -- consulta ao banco, cresce sem aviso prévio: padrão de busca-por-digitação #}
<div class="filter-bar-group relative">
    <label class="filter-label" for="filtro-x-busca">X</label>
    <div class="field-clear-wrap">
        <input type="text" id="filtro-x-busca" autocomplete="off"
            {# noqa: CR6 -- busca de sugestões, não afeta a lista paginada; quem rebusca é #filtro-x-id #}
            aria-label="Filtrar por X" placeholder="Todos (digite para buscar)"
            value="{{ x_nome_atual | default('') }}"
            hx-get="/modulo/x/buscar-filtro" hx-trigger="input changed delay:300ms"
            hx-target="#filtro-x-resultados" hx-include="this" name="q">
        <button type="button" class="btn btn-ghost btn-sm field-clear-btn"
                data-clear="#filtro-x-busca, #filtro-x-id" aria-label="Limpar filtro de X">
            <i class="fa-solid fa-eraser"></i>
        </button>
    </div>
    <input type="hidden" name="x_id" id="filtro-x-id" value="{{ x_id or '' }}"
        hx-get="/modulo/buscar" hx-trigger="change" hx-target="#tabela-modulo"
        hx-include="{lista explícita dos campos reais da lista, ver regra abaixo}"
        hx-vals='{"page": 1}'>
    <div id="filtro-x-resultados" class="dropdown-results"></div>
</div>
```

> **Regra normativa — colisão de `name` dentro de `.filter-bar` (vinculante — bug real corrigido em
> `docs/archive/prompt_pops_filtros_hx_include_colisao_q.md`, 2026-08-21):** o campo de sugestão de cada
> busca-por-digitação reaproveita `name="q"` de propósito (é o parâmetro que o próprio endpoint de
> sugestão espera) e isso é seguro **desde que** sua única requisição (`hx-include="this"`) nunca mude.
> O risco aparece nos OUTROS gatilhos do mesmo `.filter-bar` (o campo de busca textual real do módulo, os
> hidden ids de cada filtro dinâmico, e os controles de paginação via `_pag_include` em `lista.html`):
> sempre que uma `.filter-bar` tiver **dois ou mais** elementos com o mesmo `name` (o caso mais comum:
> 2+ campos de busca-por-digitação, cada um com seu próprio `name="q"` privado, ao lado do `#busca` real
> do módulo), **nenhum desses outros gatilhos pode usar `hx-include` apontando para um seletor de
> contêiner** (`#form-filtros-{dominio}` ou o form inteiro) — o HTMX serializaria também os campos de
> sugestão, que não deveriam participar, e o backend (Starlette/FastAPI) resolve parâmetros repetidos
> pegando o **último** valor da query string (não o primeiro), tornando o resultado dependente da ordem
> dos campos no HTML — comportamento nunca óbvio e fácil de quebrar sem intenção. Nesse cenário,
> `hx-include` deve enumerar explicitamente os campos reais que alimentam a lista (o `#busca` do módulo +
> os hidden ids de cada filtro dinâmico + `[name='page_size']`, regra CR6) — nunca o form inteiro. A
> mesma regra vale para `_pag_include` em `lista.html`, consumido por `partials/paginacao.html`.
> Aplicada automaticamente desde 2026-08-21 pela regra `CR7` de `scripts/check_html_conformance.py`.

**Chips de filtro** (checkboxes estilizados como pills):

O bloco `.chips-section` fica **dentro** do `<form>` de filtros (nunca como irmão fora dele) —
caso contrário, o `hx-include` compartilhado por paginação (`partials/paginacao.html`) não
alcança os checkboxes e o filtro por chip se perde ao trocar de página. O `<form>` também
carrega um campo oculto `*_tocado` (`status_tocado`/`situacao_tocado`), que distingue
"nenhum filtro aplicado" (mostra tudo, ou o default do módulo) de "usuário desmarcou todos os
badges intencionalmente" (mostra nada):

```jinja
<form id="form-filtros" class="filter-bar"
      hx-get="/documentos/buscar" hx-target="#lista" hx-trigger="change">
    <div class="filter-bar-group">
        <label class="filter-label">Tipo</label>
        <select name="tipo">
            <option value="">Todos</option>
            ...
        </select>
    </div>

    <input type="hidden" name="status_tocado" id="status-tocado" value="{{ '1' if status_tocado else '0' }}">

    <div class="chips-section">
        <div class="chips-label">Status</div>
        <div class="chips-list">
            {% for s in status_list %}
            <label class="chip-label status-filtro-chip">
                <input type="checkbox" name="status" value="{{ s }}" class="d-none"
                       {% if s in status_selecionados %}checked{% endif %}
                       hx-get="..." hx-trigger="change" hx-include="#form-filtros" hx-vals='{"page": 1}'>
                <span class="badge badge-muted" style="opacity:{% if not status_selecionados and not status_tocado or s in status_selecionados %}1{% else %}.35{% endif %};">
                    {{ s }}
                </span>
            </label>
            {% endfor %}
        </div>
    </div>
</form>
```

O toggle visual (modelo de exclusão: todos ativos por padrão; clicar em um badge ativo
desativa só ele; todos desativados → lista vazia) é implementado por
`app/static/js/modules/filtro-chips.js` (namespace `QiON.FiltroChips`) — nunca duplicar essa
lógica por página. Cada página apenas registra o form:

```js
QiON.FiltroChips.init('#form-filtros', { touchedField: 'status_tocado' });
// e, na função limparFiltros() da página:
QiON.FiltroChips.limpar('#form-filtros');
```

Para a paginação preservar o filtro na URL (permitindo F5/voltar restaurarem o estado), o
`lista.html` de cada superfície com chips define `_pag_extra_qs` antes de incluir
`partials/paginacao.html` — ver esse partial para o contrato de `_pag_base_url`/`_pag_q`/`_pag_extra_qs`.

O htmx não guarda cópia das telas no navegador: `base.html` define
`<meta name="htmx-config" content='{"historyCacheSize":0}'>`, e voltar pela seta do navegador
pede a página de novo ao servidor (com `HX-History-Restore-Request`). Por isso a URL gravada por
`hx-push-url` tem de ser a da página inteira, nunca a da parcial. `modules/htmx.js` apaga a cópia
`htmx-history-cache` gravada antes disso (item 3.43 do painel "Backlog Achados de Uso").

---

### Cabeçalho de seção

Título de seção com ação associada (ex.: "Serviços + Novo").

```jinja
<div class="section-header">
    <div class="section-title">Serviços</div>
    <button class="btn btn-ghost btn-sm"
            hx-get="/atendimento/{{ ag.id }}/servicos/novo"
            hx-target="#modal-servico-corpo">
        + Novo
    </button>
</div>
```

`.section-header .section-title` tem `margin-bottom: 0` automaticamente (a margem vem do próprio `.section-header`).

---

### Tabelas

```jinja
<div class="table-wrapper">
    <table class="table">
        <thead>
            <tr>
                <th>Nome</th>
                <th style="width:120px; text-align:right;">Ações</th>
            </tr>
        </thead>
        <tbody>
            {% for item in itens %}
            {# id obrigatório -- contrato de retorno via _anchor, ver seção seguinte #}
            <tr id="{slug}-row-{{ item.id }}">
                <td>{{ item.nome }}</td>
                <td>
                    <div class="table-actions">
                        <a href="/itens/{{ item.id }}/editar"
                           class="btn btn-ghost btn-sm">Editar</a>
                        <button class="btn btn-danger btn-sm"
                                data-acao="confirmarExcluir"
                                data-acao-args='{{ [item.id] | tojson }}'>
                            Remover
                        </button>
                    </div>
                </td>
            </tr>
            {% endfor %}
        </tbody>
    </table>
</div>

{% include "partials/paginacao.html" %}
```

**Nome com dado de apoio e número compartilhado (listas de Pessoas e de Pacientes, item 1.59).** O nome
fica numa linha só e o dado de apoio (o CPF, ou "Sem CPF") vai abaixo dele, menor e em cinza, no lugar de
uma coluna própria. Quando o telefone é de mais pessoas, a lista mostra só o selo `+N pessoas`, que abre
(sem JavaScript) um nome por linha; nas telas de detalhe o mesmo macro, sem `compacto`, mostra a lista
já aberta (`.numero-compartilhado`, `components.css`).

```jinja
<td class="text-nowrap">
    <strong>{{ p.nome_completo }}</strong>
    <small class="d-block text-muted text-sm">{{ p.cpf | fmt_cpf or 'Sem CPF' }}</small>
</td>
<td>
    <span class="text-nowrap">{{ p.telefone | fmt_tel or '—' }}</span>
    {{ ui.aviso_numero_compartilhado(p.outras_pessoas_numero, compacto=true) }}
</td>
```

---

### Navegação por âncora e destaque de linha

Toda lista gerenciável devolve o usuário à **linha exata** de onde ele saiu ao criar, editar ou
visualizar um registro — a tela não "some" no topo da página após a ação.

**Contrato estrutural (obrigatório):** o `id` da `<tr>` segue sempre `{slug}-row-{{ obj.id }}`
(ver exemplo acima). É esse `id` que o mecanismo de âncora localiza via `getElementById`.

**Mecanismo — implementação única, nunca duplicar por página:** `app/static/js/modules/htmx.js`
lê `?_anchor=` da URL, localiza a linha pelo `id`, executa
`scrollIntoView({ behavior: 'smooth', block: 'center' })`, aplica a classe `.row-highlight` e limpa
o parâmetro via `history.replaceState` (a URL final fica sem `_anchor`). As regras de **quando**
uma URL deve carregar `_anchor` (criação, edição, `cancel_url`, "← Voltar") são do domínio de
roteamento, não de UI/CSS — ver `docs/especificacao_crud_lista_gerenciavel.md` §8.

**Token e classe:**

```css
--color-row-highlight  /* destaque temporário de linha (retorno via _anchor): #fef9c3 */
```

```css
.table tbody tr.row-highlight {
    background: var(--color-row-highlight);
}
```

**Remoção do destaque:** não é por tempo (`setTimeout`) — a classe some no **próximo clique em
qualquer lugar da tabela** (`table.addEventListener('click', ..., { once: true })`). Não
reimplementar com timeout: um usuário que pausa para ler a linha destacada não deve vê-la
desaparecer sozinha.

| Faça | Não faça |
|---|---|
| `.row-highlight` aplicado exclusivamente pelo fluxo `_anchor` de `htmx.js` | Aplicar a classe manualmente para "chamar atenção" — não é utilitário de ênfase genérico |
| `background: var(--color-row-highlight)` | `style="background:#fef9c3"` solto no template |
| Uma implementação central em `modules/htmx.js` | Reimplementar scroll/destaque em `pages/*.js` |

---

**Search bar** (busca inline com HTMX) — padrão canônico real (confere com
`app/templates/pacientes/index.html`, `app/templates/pessoas_juridicas/index.html`):

```jinja
<div class="search-bar">
    <label for="busca" class="sr-only">Buscar itens</label>
    <input type="search" id="busca" name="q" placeholder="Buscar…"
           aria-label="Buscar itens"
           hx-get="/itens/buscar"
           hx-trigger="input changed delay:300ms"
           hx-target="#tabela-itens"
           hx-indicator="#busca-indicador"
           hx-include="[name='page_size']"
           value="{{ q | default('') }}">
    <span id="busca-indicador" class="htmx-indicator" aria-hidden="true"></span>
    <button type="button" class="btn btn-ghost" data-clear="#busca" aria-label="Limpar busca">Limpar</button>
</div>
```

> **Regra normativa — `.search-bar` sem `onclick`, com `data-clear` e `aria-label` (vinculante,
> verificada por `CR1`/`CR2`/`CR3` em `check_html_conformance.py`):** o input de busca (`#busca`) tem
> `aria-label` (ou `<label for="busca">` em algum lugar do template) — regra `CR2`. O botão "Limpar"
> nunca usa `onclick` inline dentro de uma `.search-bar` — regra `CR1` — e sempre tem `aria-label`
> quando usa `data-clear` — regra `CR3`. Escape hatch: `{# noqa: CR1/CR2/CR3 #}` na linha, para
> exceções legítimas.

---

### Formulários

```jinja
<div class="card">
    <form method="post" action="/itens/novo">
        <div class="section-title">Dados Básicos</div>

        <div class="form-row">
            <div class="form-group">
                <label class="required" for="nome">Nome</label>
                <input type="text" id="nome" name="nome" required>
                <span class="error-msg"></span>
            </div>
            <div class="form-group">
                <label for="cpf">CPF</label>
                <input type="text" id="cpf" name="cpf" data-validate="cpf">
                <span class="error-msg"></span>
                <span class="form-hint">Somente números</span>
            </div>
        </div>

        {# Separador de seção com margem #}
        <div class="section-title mt-6">Endereço</div>

        <div class="form-row-3">
            <div class="form-group">...</div>
            <div class="form-group">...</div>
            <div class="form-group">...</div>
        </div>

        <div class="form-actions">
            <a href="/itens/" class="btn btn-ghost">Cancelar</a>
            <button type="submit" class="btn btn-primary">Salvar</button>
        </div>
    </form>
</div>
```

`.form-row` → 2 colunas. `.form-row-3` → 3 colunas. `.form-row-4` → 3 campos + 1 botão de ação na
mesma linha (3 colunas `1fr` + 1 coluna `auto` para o botão, `align-items: end` para alinhar a base
do botão com a base dos campos). Todas colapsam para 1 coluna em `max-width: 768px`. `.form-narrow`
limita a largura máxima do `<form>` a `--form-narrow-w` (420px) para formulários de coluna única
que não devem esticar até a largura total do `.card`, ex.: `identity/alterar_senha.html`.

Campos de busca/autocomplete de seleção única dentro de um formulário seguem o mesmo componente
documentado em § Campo de busca/autocomplete (seleção única).

### Campo de senha (Mostrar/Ocultar)

Todo campo em que a pessoa digita a **própria senha de acesso** tem o botão "Mostrar"/"Ocultar": login,
recuperar senha, redefinir senha, alterar senha, aceitar convite e primeiro acesso (itens 1.68 e 1.69 do
painel Achados de Uso). O botão vem da macro `ui.botao_mostrar_senha(alvo)` e fica dentro de
`.campo-senha`, logo depois do `<input type="password">`:

```jinja
{% import "partials/_macros/ui.html" as ui %}
<div class="form-group">
    <label for="senha">Senha</label>
    <div class="campo-senha">
        <input type="password" id="senha" name="senha" required autocomplete="current-password">
        {{ ui.botao_mostrar_senha("senha") }}
    </div>
</div>
```

- A página carrega `static/js/modules/mostrar-senha.js`: nas telas standalone, antes de `</body>`; nas
  que estendem `base.html`, no `{% block extra_scripts %}`. Nas standalone, o `import` usa `-%}` para a
  página continuar começando por `<!DOCTYPE html>`.
- O botão é `type="button"` (não envia o formulário), com `aria-controls` apontando para o campo e
  `aria-pressed` `false`/`true`. O texto alterna entre "Mostrar" e "Ocultar", e o `aria-label` entre
  "Mostrar senha" e "Ocultar senha". Ao enviar o formulário, a senha volta a ficar escondida.
- `forms.css` esconde o olho próprio do Edge só dentro de `.campo-senha`
  (`.campo-senha input::-ms-reveal { display: none; }`), para não aparecerem dois botões. Os demais
  `type="password"` mantêm o olho do Edge.
- Os campos (`input`, `select`, `textarea`, `.input`) e o `.campo-senha-botao` usam
  `box-sizing: border-box` em `forms.css`. As telas standalone não carregam o reset de `sidebar.css`;
  sem isso, o padding somava-se aos 100% e o campo passava da largura da caixa.
- A mensagem de erro (`.error-msg`) e a dica (`.form-hint`/`.hint`) ficam fora de `.campo-senha`, como
  irmãs do invólucro; `validation.js` e `alterar-senha.js` procuram a mensagem no `.form-group`.
- Fora do escopo: chaves e senhas de serviço (e-mail, WhatsApp, pagamentos, certificado), que não são a
  senha de acesso de quem está digitando.

---

## Utilitários

Use utilitários somente quando a propriedade aparece em 3+ contextos distintos e não corresponde a nenhum componente existente.

### Flex

```html
<div class="flex items-center gap-2">...</div>
<div class="flex flex-col gap-3">...</div>
<div class="flex flex-wrap gap-2 justify-between">...</div>
<div class="flex-1 min-w-0">...</div>  <!-- filho que cresce sem overflow -->
```

### Espaçamento

```html
<div class="mb-4">...</div>   <!-- margin-bottom: 1rem -->
<div class="mt-6">...</div>   <!-- margin-top: 1.5rem -->
<div class="gap-2">...</div>  <!-- gap: 0.5rem (em contêiner flex/grid) -->
```

Escala disponível: `mb-1 mb-2 mb-3 mb-4 mb-6` / `mt-4 mt-6` / `gap-1 gap-2 gap-3 gap-4`.

### Tipografia

```html
<p class="text-muted">Texto secundário</p>
<span class="text-danger">Erro</span>
<span class="fw-semibold">Destaque</span>
<input class="text-uppercase" ...>  <!-- visual apenas; não altera o value -->
```

### Display e posição

```html
<input class="d-none">              <!-- display: none -->
<div class="relative">              <!-- position: relative (âncora autocomplete) -->
<textarea class="d-none">           <!-- oculto para editor JS (ex.: Quill/CodeMirror) -->
<form class="d-contents">           <!-- form como flex-item transparente -->
```

### Alinhamento em botões

```html
<button class="btn btn-ghost w-full justify-center">Ação</button>
```

### Conteúdo rico (`.rich-content`)

```html
<div class="rich-content text-base">{{ prontuario.conteudo | sanitize_html | safe }}</div>
```

Aplicar em todo contêiner que renderiza `conteudo | sanitize_html | safe` (fichas de evolução,
documentos, linha do tempo do Perfil Clínico) — limita imagens do editor Quill a `max-width: 100%`
sem afetar o restante da tipografia do bloco. Também dá ao bloco a formatação feita na barra do
editor de texto (fonte, tamanho, alinhamento, recuo e listas numeradas aninhadas), com os tokens
`--editor-*` de `tokens.css`; o PDF repete as mesmas classes em `.doc-conteudo` (`pdf.css`). Texto
sem fonte ou alinhamento escolhido fica como antes: fonte do sistema à esquerda na tela, serifada e
justificado no PDF. A imagem guarda a largura em % do texto e o alinhamento no próprio `style`
(`float: left`, `float: right` ou `display: block; margin: auto`); a imagem à esquerda ou à direita ganha
margem do lado do texto, e o bloco termina abaixo dela (`::after` com `clear: both`). A tabela do editor
(`quill-table-better`) ocupa no máximo a largura do texto, com borda fina em todas as células, a linha de
título em negrito sobre fundo claro e a largura das colunas no `style` das células; o PDF repete o desenho.

---

## Convenção de ordem de botões

### Regra fundamental

> **A ação primária fica sempre à direita.** As ações secundárias aumentam de peso da esquerda para a direita.

### Ordem padrão em `.page-actions` e `.form-actions`

```
← Voltar    Editar    Cancelar    [Assinar / Salvar / Confirmar →]
ghost       ghost     danger       primary
```

| Posição | Rótulo típico | Variante | Notas |
|---|---|---|---|
| 1 (esquerda) | `← Voltar` | `btn-ghost` | Sempre o primeiro; `←` literal no rótulo |
| 2 | `Editar` | `btn-ghost` ou `btn-secondary` | Somente quando há leitura + edição |
| 3 | `Cancelar` | `btn-danger` | Cancela a operação corrente (não "voltar") |
| Último (direita) | `Salvar` / `Confirmar` / `Assinar` | `btn-primary` | Uma única ação primária por view |

### Exemplos

```jinja
{# Página de visualização com ações #}
<div class="page-actions">
    <a href="/documentos/" class="btn btn-ghost">← Voltar</a>
    <a href="/documentos/{{ doc.id }}/editar" class="btn btn-ghost">Editar</a>
    <form method="post" action="/documentos/{{ doc.id }}/cancelar">
        <button type="submit" class="btn btn-danger">Cancelar</button>
    </form>
    <a href="/documentos/{{ doc.id }}/assinar" class="btn btn-primary">Assinar</a>
</div>

{# Formulário de edição #}
<div class="form-actions">
    <a href="{{ _cancel_url }}" class="btn btn-ghost">Cancelar</a>
    <button type="submit" class="btn btn-primary">Salvar</button>
</div>

{# Modal de confirmação #}
<div class="modal-actions">
    <button class="btn btn-ghost" data-modal-close="modal-xyz">Cancelar</button>
    <button class="btn btn-danger" id="btn-confirmar">Excluir</button>
</div>
```

### Rótulos fixos

| Intenção | Rótulo correto | Errado |
|---|---|---|
| Navegar para a lista anterior | `← Voltar` | "Voltar à lista", "Fechar" |
| Persistir dados | `Salvar` | "Gravar", "Confirmar", "OK" |
| Ação irreversível destrutiva | `Excluir` / `Cancelar` / `Revogar` | "Sim", "Confirmar" |
| Ação principal positiva em modal | `Confirmar` | "OK", "Sim" |

---

## Acessibilidade

### `:focus-visible`

Todos os interativos têm anel de foco via teclado:
- `.btn` → `outline: 3px solid var(--color-primary)`
- `.btn-pag` → idem
- `.alert-btn-fechar` → idem
- `.sb-toggle`, `.sb-item`, `.sb-group-header` → `outline: 3px solid rgba(255,255,255,.9)` (fundo escuro do sidebar)
- Links de view-tabs do calendário → outline azul

### `aria-label` para botões só-ícone

Todo botão que contém **apenas um ícone** (sem texto visível) precisa de `aria-label`:

```jinja
{# Paginação — gerado no partial, já incluso #}
<button class="btn-pag" aria-label="Próxima página" title="Próxima página" ...>
    <i class="fa-solid fa-angle-right"></i>
</button>

{# Qualquer botão ícone customizado #}
<button class="btn btn-ghost" aria-label="Remover anexo">
    <i class="fa-solid fa-trash"></i>
</button>
```

### `prefers-reduced-motion`

Todas as animações e transições são desativadas quando o sistema operacional sinaliza preferência por menos movimento:
- Transições de `.btn`, `.btn-pag`
- Animação `ag-flash` do calendário
- Transições do sidebar (colapso, chevron, labels)
- Transição de dismiss do `.alert`

### Alvos de toque

Em dispositivos touch (`pointer: coarse`), `.btn`, `.btn-sm`, `.btn-pag` e `.pag-tamanho` têm `min-height: 44px` (`var(--touch-target)`) para atender às guidelines Apple HIG e WCAG 2.5.8.

### ARIA em paginação

O contador de página usa `aria-live="polite"` para anunciar a troca de página a leitores de tela. Botões desabilitados têm `disabled` + `aria-disabled="true"`. O seletor de itens por página (`.pag-tamanho`, gerado por `partials/paginacao.html`/`partials/mensageria/chat_paginacao.html` a partir de `PAGE_SIZE_OPCOES`) tem `aria-label="Itens por página"` — na versão completa, também `<label class="sr-only">` associado por `for`/`id`; na versão compacta do chat (sem espaço para rótulo visível), só `aria-label`. `:focus-visible` usa `outline: 3px solid var(--color-primary)`, igual a `.btn-pag`.

---

## Responsividade

QiON é desktop-first com adaptação responsiva progressiva: **base única de templates e rotas**
para desktop e mobile — a diferenciação é CSS-first (media queries), com JS mínimo só onde
inevitável (drawer, view inicial do calendário). Nenhuma detecção de dispositivo no servidor
(User-Agent); tudo decidido no cliente via media query / `matchMedia`.

### Breakpoint canônico

```css
@media (max-width: 768px) { ... }
```

**768px é o único breakpoint do sistema** (já dominante em `layout.css`/`forms.css` antes desta
seção existir). Media queries não aceitam `var()` — o valor é sempre literal `768px`, nunca um
token. Não introduzir um segundo breakpoint sem atualizar esta seção.

### Drawer de navegação (mobile)

Em ≤768px, `#sidebar` deixa de ser coluna fixa (`position: sticky`) e vira **off-canvas**:
`position: fixed` + `transform: translateX(-100%)`, aberto via classe `.mob-open`
(`transform: translateX(0)`). Uma top bar fixa (`#mob-topbar`, altura `--mob-topbar-h`) com botão
`#mob-menu-toggle` (hambúrguer) alterna o drawer; `#sb-overlay` cobre a viewport quando o drawer
está aberto e fecha ao ser tocado. Escala de camadas dedicada (não reutiliza a de modais):

```css
--z-mob-topbar:  300;
--z-mob-overlay: 400;
--z-mob-sidebar: 500;  /* abaixo de --shadow-modal (1000) — modal sempre por cima do drawer */
```

O drawer **sempre inicia fechado** e não persiste estado (sem cookie). O modo colapsado de
desktop (`#sidebar.collapsed`, cookie `qion_sidebar_collapsed`) é neutralizado neste breakpoint —
largura e labels do drawer permanecem os do modo expandido; o cookie continua intocado e válido
acima de 768px. O chevron de recolher (`#sb-toggle`) some no drawer (recolher não se aplica a um
painel off-canvas).

### Aviso de tela não adaptada

Nem toda tela recebeu adaptação mobile ainda. Uma tela é declarada pronta com um `{% set %}` de
**nível superior** no template filho (fora de qualquer `{% block %}` — é assim que o Jinja2
propaga a variável para o `base.html` pai):

```jinja
{% extends "base.html" %}
{% set mobile_ready = True %}
{% block content %}...{% endblock %}
```

Sem essa declaração, `base.html` renderiza um banner dispensável reaproveitando o componente
[Alert](#alert) (`class="alert alert-warning aviso-desktop"` — herda o botão de fechar e o
comportamento de `initAlertDismiss()` automaticamente):

```jinja
{% if not mobile_ready %}
<div class="alert alert-warning aviso-desktop">
    Esta tela é otimizada para desktop. Em breve, versão para celular.
</div>
{% endif %}
```

`.aviso-desktop` só é visível em ≤768px (`display:none` acima do breakpoint). **Nunca é
bloqueio** — RBAC server-side continua a única camada de segurança; a restrição aqui é puramente
de UX.

### Inputs de autenticação — regra dos 16px

Telas de autenticação (`login`, `recuperar_senha`, `redefinir_senha`, `aceitar_convite`) são
standalone (não estendem `base.html`) e usam `--text-base` (14px) nos inputs por padrão — abaixo
do limiar de 16px que faz o iOS Safari dar auto-zoom ao focar um campo. Em ≤768px, `auth.css`
sobe o `font-size` dos inputs dessas caixas para `var(--text-md)` (16px), escopado ao contexto
auth (não altera `forms.css` global):

```css
@media (max-width: 768px) {
    .login-box input, .setup-box input, .box input,
    .login-box select, .setup-box select, .box select,
    .login-box textarea, .setup-box textarea, .box textarea {
        font-size: var(--text-md);
    }
}
```

O mesmo bloco reduz o padding das caixas (`--space-10` → `--space-6`) — em viewport de 360px o
padding original consumia ~25% da largura útil.

### Agenda em touch

Em `pointer: coarse`, o FullCalendar desabilita edição por arraste (`editable`,
`eventStartEditable`, `eventDurationEditable: false`); remarcação segue pelo fluxo formal (detalhe →
Remarcar). Desde 13/11/2026, `dateClick` funciona também no toque: tocar num horário vazio abre
`/atendimento/novo` com início e fim preenchidos, como o clique no computador. O FullCalendar
6.1.11 só dispara `dateClick` quando o toque começa e termina no mesmo horário e não houve rolagem
(`wasTouchScroll`), então rolar a agenda não abre o formulário. `eventClick` (navegar ao detalhe)
permanece sempre ativo. Em mobile
(`max-width: 768px`), a agenda sempre abre em `timeGridDay`, independente de `view=` na URL — Semana
e Mês são inacessíveis nesse breakpoint. A `headerToolbar` omite o seletor de views
(`timeGridDay,timeGridWeek,dayGridMonth`) e o mini-calendário (`.mini-cal-panel`) permanece visível,
reordenado para depois do calendário principal via CSS `order` (empilhamento em blocos — ver o
bloco `@media (max-width: 768px)` de `calendar.css`).

### Chat da Mensageria em mobile

`/mensageria/chat` (`mensageria/chat/index.html`) declara `mobile_ready = True` e adota, em
≤768px, uma navegação de duas telas estilo WhatsApp Mobile: a lista de conversas ocupa a tela
inicial e, ao tocar num item, o painel de conversa passa a ocupar a tela cheia com um botão
"voltar". O wrapper `.chat-shell` desta página recebe uma classe adicional, `chat-shell-page`
(`mensageria-chat.css`), presente **só** em `chat/index.html` — nunca em
`partials/mensageria/chat_drawer.html` (painel flutuante global), que já é `display:none` neste
breakpoint (`wapp-drawer.css`) e não deve herdar nenhuma regra nova mesmo compartilhando as
classes `.chat-*`.

Em ≤768px, `.chat-shell-page` esconde `#chat-painel` por padrão (só a `.chat-sidebar` é visível);
a classe `chat-mobile-conversa-aberta`, adicionada via JS (`chat-painel.js`) quando um `.chat-item`
real é clicado (nunca pelo autorefresh de 30s, que desde o item 3.15 do painel WhatsApp troca só as
bolhas de `#chat-thread` — distinguido via `_ehAutoRefreshDoPainel`), inverte esse estado: esconde `.chat-sidebar` e mostra
`#chat-painel`. O botão `.chat-painel-voltar` (primeiro filho de `.chat-painel-header`,
`partials/mensageria/chat_painel.html`), visível só neste breakpoint, remove a classe
`chat-mobile-conversa-aberta` via um listener delegado em `document`, retornando à lista sem
refazer nenhuma requisição HTMX. A altura de `.chat-shell-page` usa
`calc(100dvh - var(--mob-topbar-h) - var(--space-8))`, permanecendo dentro da caixa de padding
padrão do `<main>` (sem margens negativas). O link "Fila técnica" (`chat-fila-link`) é ocultado
via `display:none` neste breakpoint, sem sair do DOM.

### Tela do agendamento e formulário de agendamento em mobile

`/atendimento/{id}` (`atendimento/agendamentos/detalhes.html`), `/atendimento/novo` e
`/atendimento/{id}/editar` (`atendimento/agendamentos/form.html`) declaram `mobile_ready = True`.
Em ≤768px valem regras globais, todas dentro de `@media (max-width: 768px)` (nada muda acima desse
breakpoint): os botões de `.page-actions` (`layout.css`) e de `.form-actions` (`forms.css`)
quebram linha; `.table-actions` quebra linha e as tabelas de Serviços e de Anexos do agendamento
(`.table-empilhada`, via `ui.tabela_ou_vazio(..., classe)`) viram uma lista de cartões: nome inteiro,
valores com o rótulo de `data-rotulo` e ações em linha própria (`tables.css`); `.modal-box` e
`.modal-card-sm/md/lg` ganham altura máxima da tela com
rolagem interna (`components.css`). Na área "Documentos e Imagens" do agendamento, o botão
"Tirar foto" (`.anexo-camera`, oculto acima de 768px) abre a câmera traseira
(`<input type="file" accept="image/*" capture="environment">`, formulário
`#form-upload-anexos-camera`, mesma rota de envio); tocar na área de envio abre o seletor do
aparelho (galeria e arquivos). O Perfil Clínico ainda não declara `mobile_ready`.

---

## Faça / Não faça

### Tokens

| Faça | Não faça |
|---|---|
| `color: var(--color-muted)` | `color: #5f6f86` |
| `gap: var(--space-3)` | `gap: .75rem` ou `gap: 12px` |
| `font-size: var(--text-sm)` | `font-size: .75rem` |
| Adicionar novo token em `tokens.css` com nome semântico | Definir `:root { --minha-cor: ... }` em template |

### Estilos inline

| Faça | Não faça |
|---|---|
| `<div class="flex items-center gap-2">` | `<div style="display:flex; align-items:center; gap:.5rem;">` |
| `<p class="text-muted">` | `<p style="color:var(--color-muted);">` |
| `<div class="card mt-4">` | `<div class="card" style="margin-top:1rem;">` |
| `<button class="btn btn-ghost btn-sm">` | `<button class="btn btn-ghost" style="padding:.3rem .6rem; font-size:.8rem;">` |
| Criar arquivo `static/css/pagina.css` e carregar via `extra_head` | Escrever `<style>` diretamente no template |

### Botões

| Faça | Não faça |
|---|---|
| Usar apenas as 5 variantes canônicas | Criar `btn-confirmar-excluir`, `btn-enviar-logo`, etc. |
| `<button class="btn btn-primary">Salvar</button>` | `<input type="submit" style="...">` sem `.btn` |
| Ação primária à direita | Ação primária à esquerda ou no meio |
| `← Voltar` como `btn-ghost` | `btn-primary` em "Voltar" |
| Um único `btn-primary` por view | Dois `btn-primary` lado a lado |

### Modais

| Faça | Não faça |
|---|---|
| `data-modal-open="id"` e `data-modal-close="id"` | `data-acao="abrirModal"`/`data-acao="fecharModal"`; `onclick=` (proibido pela J4) |
| `.modal-box` para conteúdo simples | Criar estrutura de modal do zero com inline styles |
| Backdrop com `data-modal-close` | `data-fechar-modal-fundo` (removido no item 24.134); `onclick=` no fundo |

### Acessibilidade

| Faça | Não faça |
|---|---|
| `aria-label="Remover anexo"` em botões só-ícone | Botão com apenas `<i class="fa-...">` sem label |
| `title` + `aria-label` em botões de navegação | Confiar só no `title` (não acessível via teclado em todos os contextos) |
| `disabled` + `aria-disabled="true"` | Apenas `disabled` em botões de paginação HTMX |

### CSS e arquivos

| Faça | Não faça |
|---|---|
| Usar utilitário apenas quando aparece em 3+ contextos | Criar utilitário para uso pontual |
| Carregar CSS específico via `extra_head` | Importar globalmente CSS de domínio específico |
| Atualizar token existente quando mudar um valor | Duplicar valor em outra variável com nome diferente |

---

## Conformidade

### Como rodar o verificador

```bash
python scripts/check_ui_conformance.py
```

Retorna exit code `0` se não houver violações, `1` caso contrário. Adequado para uso em gate de qualidade pré-commit.

### Regra de ouro

> **Sem hex/rem cru · sem `style` estático · sem `btn-*` novas · sem `<style>` em página**

Cada regra vinculante tem um código R1–R9 ou R13:

| Regra | O que verifica | Meta |
|---|---|---|
| R1 | Nenhum `#hex` / `rgba()` cru fora de `tokens.css` | 0 |
| R2 | Nenhum `rem`/`px` cru em propriedades de dimensão nos CSS de componente/layout | 0 (ver `R2-onda1`) |
| R3 | Nenhum bloco `<style>` em template HTML | 0 |
| R4 | Apenas variantes canônicas de `.btn-*` (`primary, success, danger, secondary, ghost, link, sm, lg, block`) | 0 |
| R5 | Nenhum `<form style="display:inline">` em grupo de ação | 0 |
| R6 | Nenhum `style=""` estático em template (dinâmicos com `{{ }}` são permitidos) | 0 |
| R7 | Botão primário primeiro em grupos de ação | 0 |
| R8 | Botões só-ícone com `aria-label` | 0 |
| R9 | `tokens.css` + `components.css` carregados em páginas auth standalone | 0 |
| R13 | Nenhum conjunto de ≥4 propriedades CSS idêntico entre 2+ arquivos `.css` (extrair p/ classe utilitária). Escopo: `css/*.css` menos `tokens.css`/`pdf.css`/`offline.css`. Escape: `/* noqa: R13 */` | 0 |

`GF1` — `forms.css` deve incluir `input[type="search"]` no seletor global de inputs — Meta: 0 — verificado por `scripts/check_ui_conformance.py`.

**R14 (aviso não-bloqueante, verificado por `check_ui_conformance.py`):** o mesmo conjunto de ≥4
propriedades CSS repetido em 2+ seletores distintos (mesmo arquivo conta) é sinal de candidato a
classe utilitária. Não falha o build — corrigir exige julgamento de design (criar a classe certa,
migrar os seletores), no mesmo regime de H16/BR6/BR9. Escape: `/* noqa: R14 */`. As ocorrências de
hoje aparecem na linha R14 da saída de `python scripts/check_ui_conformance.py`.

**`R2-onda1` (aviso não-bloqueante, verificado por `check_ui_conformance.py`):** `auth.css`,
`dashboard.css`, `importacao.css` e `sidebar.css` entraram no escopo de R1–R9 na Onda 1
pós-roteiro (`COMPONENT_CSS_R2_WARN_ONLY`). Para esses 4 arquivos, **só** R2 (valor `rem`/`px` cru
de dimensão) é rebaixado a aviso — R1 (hex/rgb cru) e as demais regras continuam bloqueantes. As
ocorrências de espaçamento cru aparecem na linha `R2 (Onda 1, aviso)` do mesmo verificador; migrar
exige QA visual tela a tela, pendente de um prompt de limpeza dedicado. Os demais arquivos de
`COMPONENT_CSS` seguem com R2 **bloqueante**.
Escape por linha: `/* noqa: R2 */`.

### Regras propostas (verificador pendente)

As regras abaixo foram propostas e documentadas como intenção de design, mas **ainda não têm
verificador em `check_ui_conformance.py`** — não são "canônicas" no sentido de
`docs/padroes_canonicos.md § 5` até ganharem checagem executável.

| Regra | O que verifica | Verificador |
|---|---|---|
| R10 | Nenhum `!important` sem justificativa comentada no CSS | pendente |
| R11 | Fontes/pesos via `--font-*` de `tokens.css` (nunca `font-size` cru em px) | pendente |
| R12 | Ícones apenas via classe `fa-*` (Font Awesome), sem unicode em `<i>` | pendente |

### Acessibilidade (WCAG AA)

- `--color-muted` (`#5f6f86`) — contraste mínimo 4.56:1 sobre todos os backgrounds
- `.btn-ghost` — texto `--color-text` sobre `--color-secondary`: 13.35:1
- Touch targets ≥ 44px via `@media (pointer: coarse)` em `.btn`, `.btn-pag`, `.sb-item`
- `prefers-reduced-motion: reduce` em todos os arquivos CSS com `transition`/`animation`
- `:focus-visible` definido para todos os interativos: `.btn`, inputs, `.btn-pag`, `.sb-item`, `.agenda-nav a`

---

## Folha de Impressão (pdf.css)

`app/static/css/pdf.css` é uma **folha de impressão dedicada ao WeasyPrint**, completamente isolada do sistema de design da tela. Ela não faz parte de `COMPONENT_CSS` e não é verificada pelas regras R1–R9 — mas passa a ter verificador **próprio**: `scripts/check_pdf_conformance.py` (regras PDF1/PDF2).

### Por que a exceção existe

Documentos PDF usam:

- Unidades tipográficas (`pt`, `mm`, `cm`) em vez de `rem`/`px`
- Fonte **serifada** (`Georgia`, `Times New Roman`, `Liberation Serif`) em vez da sans-serif da UI
- Valores de cor próprios de papelaria corporativa, não mapeados nos tokens de tela
- Diretivas CSS exclusivas de impressão (`@page`, `running()`, `counter(page)`, `hyphens`, `page-break-*`)

### O que ainda se aplica

| Regra | Status |
|---|---|
| H6 — sem filtros de data/número crus no template | **Ativa** |
| H7 — `lang=""` em `<html>`, `alt` em `<img>` | **Ativa** |
| H8 — sem classes não-canônicas (`form-label`, `form-control`) | **Ativa** |
| H1, H5 — herança de `base.html`, `<script>` fora de `extra_scripts` | Excluída (arquivo standalone) |
| R1–R9 — tokens de tela, hex crus, btn-* | Excluída (folha de impressão) |

### Tokens de impressão

Todos os valores de papelaria vivem em variáveis no topo de `pdf.css`:

| Variável | Valor padrão | Propósito |
|---|---|---|
| `--pdf-font-serif` | `"Georgia", "Times New Roman", "Liberation Serif", serif` | Família de fontes do corpo |
| `--pdf-font-mono` | `"Courier New", monospace` | Hash SHA-256 |
| `--pdf-divisoria-cor` | `#333333` | Cor das linhas divisórias |
| `--pdf-divisoria-peso` | `0.5pt` | Espessura das linhas divisórias |
| `--pdf-qr-tamanho` | `57pt` (≈ 2 cm) | Tamanho de cada QR Code (os 2 ficam lado a lado) |
| `--pdf-qr-celula` | `170pt` | Largura de cada QR com a nota abaixo |
| `--pdf-ass-img-altura` | `34pt` | Altura máxima da imagem da assinatura |
| `--pdf-ass-img-largura` | `120pt` | Largura máxima da imagem da assinatura |
| `--pdf-ass-espaco-topo` | `18pt` | Espaço entre o texto e o bloco de assinatura |
| `--pdf-cor-principal` | `#1a1a1a` | Texto principal e bordas de assinatura |
| `--pdf-cor-secundaria` | `#444444` | Sub-títulos, cargo, CPF pessoa |
| `--pdf-cor-terciaria` | `#555555` | Dados discretos (CNPJ, contato) |
| `--pdf-cor-nota` | `#777777` | Rodapé, notas de validade |
| `--pdf-fonte-arial` | `"Liberation Sans", "Arial", sans-serif` | Fonte "Arial" do editor de texto |
| `--pdf-fonte-times` | `"Liberation Serif", "Times New Roman", serif` | Fonte "Times" do editor de texto |
| `--pdf-fonte-courier` | `"Liberation Mono", "Courier New", monospace` | Fonte "Courier" do editor de texto |
| `--pdf-tam-pequeno` | `0.75em` | Tamanho "Pequeno" do editor de texto |
| `--pdf-tam-grande` | `1.5em` | Tamanho "Grande" do editor de texto |
| `--pdf-tam-muito-grande` | `2.5em` | Tamanho "Muito grande" do editor de texto |
| `--pdf-recuo` | `3em` | Um nível de recuo do editor de texto (`ql-indent-N`) |

### Regra de manutenção

Qualquer novo valor de papelaria (cor, tamanho, fonte) deve entrar como variável no bloco `:root` de `pdf.css`, **não** como valor literal em seletores individuais. Essa regra (PDF1) agora é garantida automaticamente por `scripts/check_pdf_conformance.py`. Veja o padrão canônico completo em `docs/papelaria_documentos.md`.

---

## Identidade Visual (Marca)

A logomarca oficial do QiON (três níveis — ícone isolado, ícone+wordmark, ícone+wordmark+tagline — cada um em ciano/branca/preta) vive em `app/static/img/marca/`. Regras de nomenclatura, qual variante usar em cada superfície (sidebar, telas de autenticação, favicon/PWA, materiais impressos) e o que **não** é a marca do QiON (a logomarca do cliente em `cabecalho_logomarca`/`pj.logomarca_foto` é um conceito separado) estão detalhadas em `docs/prompt_identidade_visual_qion.md`. Não duplicar essas regras aqui — apenas referenciar. O sistema usa só os cinco arquivos de nome neutro da mesma pasta (`icone.png`, `logo.png`, `favicon.png`, `icon-192.png`, `icon-512.png`); a troca da marca em forks está em `docs/licenciamento.md`.
