# Especificação Técnica Canônica — Módulo CRUD com Lista Gerenciável

**Referência de implementação:** `pessoas-juridicas/`
(`app/routers/pessoas_juridicas.py`, prefixo `/pessoas-juridicas`, + templates/service/repo correspondentes)

Este documento é a **fonte de verdade** para **desenvolver e auditar** interfaces CRUD no QiON.
Complementa (não substitui) `docs/design_system.md` (UI/CSS), `docs/js_architecture.md` (JS) e
`docs/template_architecture.md` (HTML/Jinja2), todos amarrados por `docs/padroes_canonicos.md` e
verificáveis por `python scripts/check_conformance.py`.

> **Nota de nomenclatura (grandfathered):** a função real deste documento é **Padrão canônico de referência** (§2.2 de `docs/protocolo_editorial_documentacao.md`) — tem verificador automático real (regras `CR*`/`L*`/`BR*`), o que legitima a autodenominação "Canônica" no título. Mantém o prefixo `especificacao_` em vez de ficar sem prefixo (como os demais membros da função §2.2) por decisão de Augusto em 2026-09-03: são 67 referências cruzadas, e o ganho de renomear seria puramente cosmético.

---

## 0. Princípios canônicos de UI/UX (o porquê das regras)

- **Consistência:** todo CRUD tem a mesma anatomia (lista gerenciável → detalhe → form único), os mesmos
  nomes de rota/contexto e o mesmo sistema de botões. O usuário aprende uma vez, vale para todos os módulos.
- **Feedback imediato:** toda ação confirma resultado (`?ok=1` + `alert-success`, ou toast via header
  `X-Toast-Success`/`X-Toast-Error` tratado por `modules/htmx.js`); busca e paginação atualizam via HTMX.
- **Prevenção de erro:** ações **destrutivas/irreversíveis** exigem **confirmação em modal**; um botão de
  ação só é renderizado quando a ação é válida — **nunca** `disabled` (affordância honesta).
- **Hierarquia clara:** **uma** ação primária por contexto; ordem canônica dos grupos de ação
  (`Voltar`/ghost à esquerda → secundárias → **destrutiva** → **primária** à direita).
- **Acessibilidade (WCAG AA):** todo controle tem rótulo (`<label for>` ou `aria-label`); foco visível
  (`:focus-visible`); alvos de toque ≥ 44px; estados anunciados (`aria-live`) a leitores de tela.
- **Estados explícitos:** vazio (`empty-state`), carregando (`hx-indicator`) e erro (`alert-error`/`422`)
  são sempre tratados — nunca uma tela "muda".
- **Sem inline:** zero `onclick`/`<script>`/`style` estático; comportamento em módulos JS canônicos,
  estilo em CSS canônico (ver §7 e §10).

---

## 1. Arquitetura de Camadas

```
Router → Service → Repository
```

| Camada | Responsabilidade | Proibido |
|---|---|---|
| Router | HTTP: recebe request, chama service, retorna response/template | Lógica de negócio; SQL direto |
| Service | Validação, regras de negócio, transações `BEGIN IMMEDIATE` | Dependências HTTP; acesso direto ao banco fora de transação |
| Repository | SQL puro via `sqlite3`; funções atômicas por operação | Transações (papel do service); lógica de negócio |

---

## 2. Estrutura de Arquivos

```
app/
├── routers/{dominio}.py
├── services/{dominio}.py
├── repositories/{dominio}.py
├── templates/
│   ├── {dominio}/
│   │   ├── index.html          ← página completa com search-bar + div#tabela-{slug}
│   │   ├── detalhe.html        ← visualização de registro individual
│   │   └── form.html           ← formulário novo/editar (único template, dois modos)
│   └── partials/{dominio}/
│       ├── lista.html          ← tabela + paginação (retornado pelo GET /buscar)
│       └── linha.html          ← <tr> individual (retornado pelos POSTs de toggle)
```

> **Nomenclatura (confirmada 2026-07-04):** a página completa do domínio usa `index.html`.
> O nome `lista.html` é reservado ao **partial** (`partials/{dominio}/lista.html`), que é uma
> entidade distinta (tabela + paginação, retornado por `GET /buscar`). Versões anteriores desta
> especificação usavam `lista.html` também para a página completa — divergência corrigida.

---

## 3. Tabela de Rotas

| Método | Caminho | Handler | Retorna |
|---|---|---|---|
| `GET` | `/` | `lista` | página completa `index.html` |
| `GET` | `/buscar` | `buscar` | partial `partials/{dominio}/lista.html` (HTMX) |
| `GET` | `/nova` | `get_nova` | `form.html` (`obj=None`) |
| `POST` | `/nova` | `post_nova` | redirect `/{id}?ok=1` ou `form.html` 422 |
| `GET` | `/{id}` | `detalhe` | `detalhe.html` |
| `GET` | `/{id}/editar` | `get_editar` | `form.html` (`obj=<objeto>`) |
| `POST` | `/{id}/editar` | `post_editar` | redirect `/?ok=1&_anchor={slug}-row-{id}` ou `form.html` 422 |
| `POST` | `/{id}/ativar` | `post_ativar` | partial `linha.html` (HTMX swap) |
| `POST` | `/{id}/desativar` | `post_desativar` | partial `linha.html` (HTMX swap) |
| `POST` | `/{id}/excluir` | `post_excluir` | redirect `/?ok=1` ou `detalhe.html` 422 |

Rotas adicionais (quando aplicável ao domínio):

| Método | Caminho | Retorna |
|---|---|---|
| `POST` | `/{id}/vincular` | redirect `/{id}?ok=1` |
| `POST` | `/{id}/desvincular` | redirect `/{id}?ok=1` |
| `POST` | `/{id}/logomarca` | redirect `/{id}?ok=1` ou `detalhe.html` 422 |
| `POST` | `/{id}/logomarca/remover` | redirect `/{id}?ok=1` |

---

## 4. Padrões do Router

### 4.1 Helpers privados obrigatórios

```python
def _ctx_lista(usuario_id, conn, q, page, page_size) -> dict:
    """Centraliza a montagem de contexto compartilhado entre GET / e GET /buscar."""
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar(usuario_id, conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido)
    objs = svc.listar(usuario_id, conn, busca=busca,
                      offset=paginacao["offset"], limit=page_size_resolvido)
    return {"objs": objs, "paginacao": paginacao, "q": q}

def _extrair_dados_form(form) -> dict:
    """Normaliza campos: strip(), upper() em texto, lower() em e-mail, None para vazio."""
```

Nenhuma constante `_POR_PAGINA` local: `page_size` chega como query opcional (`page_size: int | None = Query(None)`,
mesma tipagem de `page` — preserva o 422 nativo do FastAPI para valor não-numérico; isento da BR3 pelo nome, §4.6) e é resolvido via
`resolver_page_size()` (`app/utils.py`) tanto no router `GET /` quanto no `GET /buscar`.

Helpers adicionais por domínio (ex.: `_is_ativa`) ficam neste módulo quando são consultas
escalares simples que não justificam uma função de service.

### 4.2 Dualidade GET / (página completa) vs GET /buscar (partial HTMX)

```python
@router.get("/")
async def lista(request, page=1, q="", ...):
    return template("dominio/index.html", _ctx_lista(...))

@router.get("/buscar")
async def buscar(request, q="", page=1, ...):
    return template("partials/dominio/lista.html", _ctx_lista(...))
```

Os dois handlers compartilham `_ctx_lista()`. A única diferença é o template retornado.

### 4.3 PRG Pattern (Post/Redirect/Get)

| Ação | Destino do redirect |
|---|---|
| Criação bem-sucedida | `/{id}?ok=1` (detalhe, com feedback) |
| Edição bem-sucedida | `/?ok=1&_anchor={slug}-row-{id}` (lista, com scroll na linha) |
| Exclusão bem-sucedida | `/?ok=1` |
| Vincular / desvincular | `/{id}?ok=1` |
| Erro de validação | re-render do mesmo template com `status_code=422` |

Sempre `status_code=303` nos redirects.

### 4.4 Toggle HTMX (ativar/desativar)

Routes de toggle retornam o `<tr>` atualizado, **não** um redirect:

```python
@router.post("/{id}/ativar")
async def post_ativar(request, obj_id, usuario_id, conn):
    erro = None
    try:
        svc.reativar(obj_id, usuario_id, conn)
    except ValueError as e:
        erro = str(e)

    row = repo.buscar_por_id(obj_id, usuario_id, conn)
    if not row:
        return HTMLResponse("", status_code=204)

    obj = dict(row)
    obj["campo_calculado"] = ...  # enriquecer conforme domínio
    resposta = template("partials/dominio/linha.html", {"obj": obj})
    if erro:
        aplicar_toast(resposta, erro=erro)  # app/utils.py — devolve 200 + X-Toast-Error
    return resposta
```

O mesmo padrão se aplica ao `/desativar`. A resposta continua `200`: o guard rejeitado
não impede o re-render (a linha volta ao estado real e o `X-Toast-Error` avisa o usuário).
Nunca `except ValueError: pass` silencioso puro. O verificador `check_backend_conformance.py`
reconhece esse formato (corpo só com `erro = str(e)` e `aplicar_toast(..., erro=erro)` adiante na
mesma função) e não pede `# noqa: BR6` (regra BR6, aviso; item 17.41 do Backlog QiON).

**Valor pedido, nunca invertido.** Cada rota diz o valor que quer gravar: `/ativar` grava 1 e
`/desativar` grava 0 (o mesmo vale para outra chave de liga e desliga, como `/agenda/adicionar` e
`/agenda/remover` em `app/routers/servicos.py`). O serviço recebe esse valor
(`definir_ativo(id, ativo, conn, usuario_id=...)`), relê o registro **dentro** do `BEGIN IMMEDIATE`
e, se ele já está no valor pedido, não grava nem registra auditoria: o clique duplo e o pedido
repetido deixam o mesmo estado. Nunca uma rota `/toggle` nem um serviço que inverte o valor lido
(`SET ativo = NOT ativo`, `if existente["ativo"]: desativar(...)`): o segundo clique desfaria o
primeiro, e `/ativar` desativaria um registro que já estava ativo. O guarda
`tests/test_rotas_sem_inversao.py` reprova rota com `toggle` no caminho, função `toggle` em
`app/services/` ou `app/repositories/` e, em qualquer arquivo de `app/`, a linha que inverte o
valor lido: no SQL (`SET x = NOT x`, `1 - x`, `x ^ 1`, `(x = 0)`, `CASE WHEN x`, `IIF(x, ...)`) e
no Python (`0 if linha["x"] else 1`, `int(not linha["x"])`, `1 - linha["x"]`). Limite: o guarda
lê linha por linha e não vê a inversão partida em duas linhas, feita numa variável antes do
`UPDATE` ou escolhida por `if` sobre o valor lido (`if existente["ativo"]: desativar(...)`); para
esses casos vale a revisão.

### 4.5 Formulário — dois modos, um template

```python
# Novo
{"obj": None, "action_url": "/{prefixo}/nova",
 "cancel_url": "/{prefixo}/", "dados": {}}

# Editar
{"obj": <dict>, "action_url": f"/{prefixo}/{id}/editar",
 "cancel_url": f"/{prefixo}/?_anchor={slug}-row-{id}", "dados": {}}

# Re-render com erro de validação (422): vale o que foi enviado (ver "Volta com erro", abaixo)
{"obj": ..., "action_url": ..., "cancel_url": ...,
 "dados": dict(form), "erro": str(e)}  # lista marcada: form.getlist("<campo>")
```

`cancel_url` é sempre injetado pelo router. O template nunca constrói URLs de navegação.

**Volta com erro — vale o que foi enviado (vinculante; item 1.3 do painel "Backlog Aprendizado
Coevolutivo"):** quando o `POST` reabre o formulário com erro, a tela mostra o que a pessoa enviou,
não o que está no banco. No editar, o valor enviado vence o do banco (nunca `valor_do_banco or
enviado`, nem objeto do banco sem os campos enviados por cima).

1. Todo campo enviado volta com o valor enviado, inclusive vazio: campo que a pessoa limpou volta
   limpo.
2. Campo desabilitado na tela volta com o valor do banco: o navegador não o envia.
3. Escolha feita por busca (pessoa, paciente, profissional, operadora, categoria) volta com o id
   oculto e o nome juntos, nunca um sem o outro. Se a escolha foi descartada pela conferência da
   busca (`MSGS_ESCOLHA_DESCARTADA` em `app/services/pessoas_duplicidade.py`), volta o texto
   digitado e o id vazio (itens 3.7 e 3.13 do painel "Backlog Achados de Uso"). Texto digitado na
   busca sem escolher ninguém volta do mesmo jeito: o texto como foi digitado e o id vazio, salvo as
   exceções abaixo (item 1.13 do painel "Backlog Aprendizado Coevolutivo"). O formulário nunca
   tem dois campos com o mesmo `name`: o navegador envia os dois e o servidor usa um só.
4. Lista marcada (caixas de seleção, seleção múltipla) volta marcada como foi enviada; nada marcado
   volta desmarcado. Leia com `form.getlist(...)`: `dict(form)` guarda só o último valor.
5. Senha, código de confirmação e arquivo não voltam: a pessoa digita ou escolhe de novo.

**Exceções à volta do enviado** (decisões de 26/11/2026, no item 1.3):

- Caixa que confirma uma ação que não se desfaz (a de confirmação da mesclagem de cadastros) volta
  desmarcada: a pessoa confirma de novo.
- Campo somente leitura derivado de uma escolha (o "Número de destino" da fila e do chat) mostra o do
  cadastro, não o enviado, que pode estar antigo.
- Texto digitado na busca de profissional sem escolher ninguém, na fila e no chat, não volta: sem id
  vale o usuário da sessão, e o texto mostraria um nome que não será gravado.
- Opção que deixou de existir enquanto a tela estava aberta (categoria de POP inativada) não volta: o
  campo fica em "Selecione...".

**Verificada:** `tests/test_rotas_volta_com_erro.py` acha toda rota de escrita que reabre uma tela
com erro (`TemplateResponse` com `status_code` diferente de 200, ou com chave `erro…` no contexto,
inclusive atribuída depois, como `contexto["erro"] = …`; na rota ou numa função do mesmo router que
ela chama) e exige que ela esteja em `_PROVA_DA_VOLTA`, com o teste que envia valores e um erro e
confere que eles voltam, ou em `_SEM_CAMPOS_A_DEVOLVER`, com o motivo. Rota nova que reabre tela com
erro quebra o teste até ser classificada. **Fora do guarda:** as rotas de importação
(`…/importar/analisar` e `…/importar/confirmar`) mostram o erro num parcial de resultado, que a
descoberta não vê; elas só recebem arquivo, sem campo a devolver.

### 4.6 Query params opcionais de filtro — nunca `int | None` direto (regra BR3, vinculante)

Formulários de filtro HTMX enviam **todos** os campos via `hx-include` — um select "Todos"
ou campo vazio chega ao endpoint como **string vazia** (`?categoria_id=`). FastAPI **não**
converte `""` para `int | None` e responde **422 para a requisição inteira**, derrubando os
demais filtros (recorrência histórica: filtro "Todos" da auditoria/filas em v1.30.x; filtros
de POPs em v1.34.x).

Padrão obrigatório em endpoints de listagem/busca (`GET /` e `GET /buscar`): receber o
parâmetro como `str = ""` e converter com `query_int_opcional` (`app/utils.py`):

```python
from app.utils import query_int_opcional

@router.get("/buscar", response_class=HTMLResponse)
async def buscar(
    request: Request,
    q: str = "",
    categoria_id: str = "",          # ← nunca int | None
    ...
):
    cat_id = query_int_opcional(categoria_id)   # "" / inválido → None
```

Proibido: `categoria_id: int | None = None` (ou `Query(None)`) para query param alimentado
por formulário de filtro. Exceções legítimas (param nunca alimentado por form HTMX) exigem
`# noqa: BR3` com justificativa na linha do parâmetro. Verificado por `check_backend_conformance.py`
(regra BR3), por AST, só nos parâmetros de funções de rota (decorador `@router.get`, `post`, `put`,
`patch`, `delete` ou `api_route`): helper sem decorador de rota não recebe query string e não é
verificado. `page_size`, `primeiro_registro` e `ret_page_size` são isentos pelo nome
(`BR3_PARAMS_PAGINACAO`): vêm do `<select>` de `PAGE_SIZE_OPCOES`, de `hx-vals` numérico ou de
hidden com `default(0)` e mantêm o 422 nativo, como `page` (item 17.9 do Backlog QiON, R6-04).

> **Regra BR6 (aviso não-bloqueante, verificada por `check_backend_conformance.py`):** todo bloco
> `except ... ValueError ...:` de um `try:` que chama um service (`svc*.`/`service*.`) deve definir
> um status HTTP de erro explícito — `status_code=422/404/409` no `Response`/`TemplateResponse` de
> erro, ou `raise HTTPException` — nunca deixar a falha de validação responder 200 implícito
> (padrões flagrados: `except ...: pass` em handler de toggle seguido de redirect 303; `return
> HTMLResponse(...)` de erro sem `status_code`). É **aviso**, não vinculante: corrigir cada ponto
> exige checar o comportamento de swap do HTMX daquela tela (`hx-swap`/`hx-target` podem assumir
> 200), trabalho de produto e não fix mecânico — mesma classe de risco da reclassificação de H16.
> O verificador olha só o corpo do próprio `except` e aceita como tratamento, além de
> `status_code=` e `raise HTTPException`: `raise ErroTela(...)` (`app/erros.py`), `status_da_recusa(`
> e `aplicar_toast(..., erro=...)`; aceita também o toggle do §4.4 (corpo só com `erro = str(e)` e
> `aplicar_toast(..., erro=erro)` adiante na mesma função). Backlog dos pontos encontrados em
> `docs/analise_regras_validacao_conformidade.md § 9`. `# noqa: BR6` na linha do `except` para
> exceções (ex.: helper que devolve a tela com status de erro, como
> `_detalhe_transacao_com_erro` do Financeiro, que o verificador não segue).

> **Regra BR9 (aviso não-bloqueante, verificada por `check_backend_conformance.py`):** função de
> rota de `app/routers/*.py` (com decorador de rota) que recebe filtro de data (`data_inicio: str` / `data_fim: str`, com ou sem
> `= ""`/`| None`) deve validar o formato antes de repassar à query. Sem isso, uma data malformada
> não gera erro: gera um `WHERE date(col) >= '...'` que silenciosamente não bate com nada (bug de
> correção silenciosa, pior que erro explícito). **Padrão canônico (Onda 2):** chamar
> `app/utils.py::sanitizar_periodo(data_inicio, data_fim)` no corpo da rota — ele valida via
> `date.fromisoformat`, **descarta** o valor malformado (trata como filtro ausente, nunca 422) e
> devolve a mensagem para `aplicar_toast(resp, aviso=...)` (`X-Toast-Warning`). O verificador para
> de sinalizar ao ver `fromisoformat` **ou** `sanitizar_periodo(` no corpo. Parâmetros prefixados
> `ret_` (só passagem de querystring de retorno, nunca alimentam SQL) não contam. Helper sem
> decorador de rota fica fora da regra: recebe os valores já tratados pela rota chamadora (item
> 17.40 do Backlog QiON). `# noqa: BR9` na linha do `def` da rota para exceções.

### 4.7 Rotas restritas por posse (dono do registro) — nunca colapsar 404 com 403

Rotas de mutação/criação frequentemente distinguem dois casos que **parecem** iguais para o
usuário sem posse, mas exigem tratamento distinto: "o registro não existe" (404) e "o registro
existe, mas pertence a outro usuário" (403). Colapsar os dois em um único `None`/404 genérico
produz uma mensagem enganosa ("não encontrado" para algo que existe) e, combinado com um botão
ou redirect que não checa posse antes de apontar para essa rota, gera um beco sem saída: o
usuário é levado a uma ação que o backend sempre vai recusar.

Regras obrigatórias:

- Quando uma rota distingue "não existe" de "existe mas não pertence ao usuário", **sempre**
  retornar códigos e mensagens diferentes (404 vs. 403) — nunca um helper que colapsa os dois
  casos em `None`/404 genérico. Exceção: rota exclusivamente interna a um fluxo onde a posse já
  foi validada antes por outra checagem no mesmo handler — nesse caso, documentar a exceção no
  próprio código (comentário explicando por que o colapso é seguro ali).
- Qualquer botão/link que aponte para uma rota restrita por posse deve ser condicionado, na
  própria renderização, à **mesma** checagem de posse usada pelo backend — nunca oferecer uma
  ação que o backend vai recusar (princípio "affordância honesta", §0).
- Redirecionamentos automáticos (303) para uma rota de mutação restrita por posse devem validar
  a posse **antes** de redirecionar; se o usuário atual não tem posse, renderizar a tela de
  origem (com estado vazio, se aplicável) em vez de encaminhar para uma rota que vai recusar o
  acesso.

**Exceções escritas (decisão de Augusto, 09/12/2026, itens 19.129 e 19.130 do Backlog QiON):** nestes
dois casos a rota responde 404 ao que existe e não é do usuário, igual ao que não existe, e o código
diz isso num comentário. Um inventário de posse que ache esses pontos não os aponta como defeito.

- **Paciente sem vínculo** (`app/routers/pacientes.py`, `_acesso_permitido` e `_paciente_ou_404`): o
  profissional sem agendamento com o paciente recebe "Paciente não encontrado" (404) em todas as rotas
  do paciente. São dados de saúde: quem não atende o paciente não fica sabendo se ele existe. O 403
  "Acesso não permitido para este papel." fica para as restrições de papel, como a do profissional com
  vínculo que edita o cadastro fora do atendimento.
- **Pessoa jurídica de outro usuário** (`app/repositories/pessoas_juridicas.py`, `buscar_por_id`, que
  toda a pilha usa com o dono no `WHERE`): é cadastro privado de cada usuário, que nenhuma tela mostra
  a outro; responde "Pessoa jurídica não encontrada." (404).

**Precedente:** bug de produção "Agendamento não encontrado" em `GET /prontuarios/novo/{id}` —
`_ctx_agendamento` (`app/routers/prontuarios.py`) colapsava "agendamento inexistente" e
"agendamento de outro profissional" em `None`/404, e tanto o gateway (`gateway_agendamento`)
quanto o botão "+ Novo" (`lista_agendamento.html`) redirecionavam/apontavam para essa rota sem
checar posse — administrador/colaborador viam a mensagem "não encontrado" para agendamentos que
existiam. **Revisão (09/12/2026, item 19.113):** os dois helpers da Ficha e as rotas de
`app/routers/atendimento.py` passaram a responder 404 ao agendamento que não existe e 403
("Agendamento pertence a outro profissional") ao de outro profissional.

**Precedente 2:** módulo Documentos (`app/templates/documentos/visualizar.html` e
`partials/documentos/lista*.html`) renderizava os botões `Reabrir`, `Cancelar`,
`Assinar com ICP-Brasil`, `Editar` e `Finalizar` apenas condicionados ao `status` do registro,
nunca à posse do usuário atual — qualquer administrador/colaborador com acesso de visualização
ao documento (via `eh_dono_ou_gestor`) via também botões de mutação que o back-end sempre
recusava. Corrigido definindo, no router, flags de posse (`is_owner` e, quando aplicável,
`pode_administrador`) e propagando-as ao contexto do template — nunca inferir posse dentro do
Jinja a partir de dados não carregados (o SELECT da listagem nem sequer trazia `usuario_id`).

**Regra adicional:** quando uma exceção de posse é restrita a um papel específico (ex.:
`administrador`, mas não `colaborador`), **não reutilizar** o helper genérico
`eh_dono_ou_gestor` (que trata os dois papéis de forma igual) — criar/usar um helper nomeado
específico (`eh_dono_ou_administrador` em `app/utils.py`) e aplicá-lo de forma idêntica no
template e no service/router correspondente. Divergência entre a checagem do botão e a
checagem do back-end é o próprio bug que este padrão existe para prevenir.

**Revisão (12/11/2026):** a regra de posse do módulo Documentos mudou — colaborador e administrador
editam rascunho e enviam pelo WhatsApp documento de qualquer profissional, e o administrador também
reabre. Tabela por botão e papel em `docs/especificacao_modulo_documentos_filtrado.md` §5. O princípio
deste precedente continua: o botão e o servidor usam a mesma regra auxiliar.

**Precedente 3 (17/11/2026):** Ficha de Evolução (`prontuarios/lista_agendamento.html` e
`prontuarios/visualizar.html`) mostrava `Editar`, `Assinar`, `Remover` e `Reabrir` pelo status da
ficha e da agenda, sem a posse; o administrador e o colaborador viam as ações na ficha de outro
profissional e o servidor recusava (`Acesso negado`). Corrigido com a flag `eh_responsavel`
(`prontuarios.usuario_id` = usuário atual) calculada no router, a mesma regra dos serviços de
`app/services/prontuarios.py`: quem não é o responsável vê só `Ver`, em qualquer status. O
JavaScript da lista também deixou de navegar para `resp.url` quando o servidor responde erro
(levava a `{"detail":"Method Not Allowed"}`): mostra a mensagem do servidor num aviso, como a tela
do agendamento já fazia (`atendimento/agendamentos/detalhes.html`).

Regra de checklist/code review — **não** verificada por `check_backend_conformance.py`: o padrão
depende de entender qual checagem cada handler faz (semântico, não detectável por regex sobre
padrões textuais simples como as regras `BR*`/`CR*` existentes).

### 4.8 Erro mostrado ao usuário — nunca texto puro (regra BR13, vinculante)

Rota de tela que recusa o pedido (registro não encontrado, acesso negado, status que não permite a
ação) usa `raise ErroTela(mensagem, status)` de `app/erros.py`, nunca
`return HTMLResponse("mensagem", status_code=...)`. O tratador de `app/main.py` escolhe a resposta
pelo tipo de pedido:

| Pedido | Resposta |
|---|---|
| Navegação (`Sec-Fetch-Mode: navigate`, ou `Accept` com `text/html` sem esse cabeçalho) | página avulsa `erro.html` (sem o menu do sistema), com a mensagem e o botão `← Voltar` |
| HTMX (`HX-Request`) | mesmo status, com a mensagem em `X-Toast-Error` (aviso de `htmx.js`) |
| `fetch()` e demais | `{"erro": mensagem}` em JSON, lido por `QiON.UI.mensagemErro` |

Os erros padrão do FastAPI seguem a mesma regra na navegação: rota inexistente (404), método errado
(405, que antes mostrava `{"detail":"Method Not Allowed"}`), papel sem acesso (403), dados inválidos
(422) e erro interno (500) abrem a página do sistema; fora da navegação a resposta JSON não muda. A
página é standalone (não estende `base.html`): também aparece sem sessão (verificação pública de
documento, link de pagamento). `HTMLResponse("")` (204 do HTMX, bloco vazio) continua permitido.
Rota chamada por `fetch()` ou HTMX também usa `raise ErroTela`, nunca `JSONResponse({"erro": ...})`: o
tratador devolve `{"erro": mensagem}` ao `fetch()` e o aviso ao HTMX, e quem chega à rota navegando vê
a página de erro, não o JSON cru (item 1.5 do painel "Backlog Aprendizado Coevolutivo").

Recusa que vem do serviço (`except ValueError as e`) sai com o código do tipo de recusa: o serviço
levanta `RegistroNaoEncontradoError` (404), `AcessoNegadoError` (403) ou `AcaoNaoPermitidaError` (409),
de `app/services/recusas.py`, e a rota usa `raise ErroTela(str(e), status_code=status_da_recusa(e))`;
o `ValueError` comum (regra de formulário) fica 422. A conferência do registro na rota antes do serviço
(desenho do item 1.103) continua onde existe; o tipo cobre o que só o serviço vê (estado do registro,
outro pedido no meio). Exceção: o cadastro rápido (`/pessoas/novo-inline` e `/pacientes/novo-inline`)
responde 422 fixo, porque ali o 409 é a barreira de duplicidade lida por `cadastro-rapido-pessoa.js`
(item 1.125 do painel "Backlog Achados de Uso").
O id que veio no corpo do formulário e aponta para um cadastro que saiu da mesclagem também fica 422
(decisão do item 3.26: a tela pede para escolher de novo); o mesmo id no endereço da rota é 404 (dependência
`recusar_pessoa_mesclada`), e na mesclagem o estado dos dois cadastros que impede mesclar é 409 (item 1.127).
A rota nunca escolhe o código pelo texto da mensagem (`"não encontrado" in msg`): mensagem reescrita ou no
feminino mudava o código sem aviso (item 1.128). Nenhum código de `app/` decide pela palavra da mensagem de uma
exceção, em nenhuma forma (`in`, `==`, `!=`, `startswith`, `endswith`) e com nenhum nome de variável, nem numa
função auxiliar que receba a mensagem; `tests/test_recusa_nunca_pelo_texto_da_mensagem.py` reprova e guarda a
lista do que fica de fora, cada caso com o motivo: texto do SQLite ou de biblioteca, e a classificação do erro de
anexo no relatório da importação, que não escolhe código de resposta (item 1.129).

**Verificada:** `check_br13` em `scripts/check_backend_conformance.py` reprova `HTMLResponse` ou
`PlainTextResponse` com texto literal não vazio (posicional, `content=` ou f-string) em
`app/routers/*.py` (`PlainTextResponse` desde 17/11/2026, item 1.44 do painel "Backlog Achados de
Uso"; o texto vindo de variável, como o da licença em `/sobre/licenca`, segue permitido). Desde o
item 1.5 do painel "Backlog Aprendizado Coevolutivo", reprova também o texto da exceção capturada
(`HTMLResponse(str(e))`) e `JSONResponse` com a chave `"erro"`. Escape: `# noqa: BR13` na linha,
com o motivo (único hoje: a resposta ao provedor de pagamento em `app/routers/pagamentos_webhook.py`).

**Precedente (17/11/2026, itens 1.37 e 1.38 do painel "Backlog Achados de Uso"):** 147 respostas
em texto puro em 15 routers trocadas por `ErroTela`; o "Finalizar Atendimento" de
`prontuarios/visualizar.html` navegava para `resp.url` sem olhar `resp.ok` e mostrava
`{"detail":"Method Not Allowed"}` (regra J15 de `docs/js_architecture.md`).

---

## 5. Padrões do Repository

### 5.1 Filtro reutilizável

```python
_SELECT_COLS = """
    SELECT id, usuario_id, campo_a, campo_b, ...
    FROM tabela
"""

def _filtros(usuario_id, busca) -> tuple[str, list]:
    conds = ["usuario_id = ?"]
    params = [usuario_id]
    if busca:
        termo = f"%{busca}%"
        conds.append("(normalize(campo_texto) LIKE normalize(?) OR codigo LIKE ?)")
        params.extend([termo, termo])
    return f"WHERE {' AND '.join(conds)}", params
```

`normalize()` é função SQLite registrada em `database.py` — busca acento-insensível.
Para campos sem acento (CNPJ, datas, códigos) usar `LIKE` direto.

> **Regra BR1/BR2 (vinculante, verificada por `check_backend_conformance.py`):** toda comparação
> `LIKE` sobre coluna de texto em `app/repositories/*.py` usa `normalize(col) LIKE normalize(?)`
> (`BR1`) — nunca o padrão não-canônico `LIKE '%' || ? || '%'` (`BR2`). Colunas de código/numéricas
> sem acento a normalizar (`cpf`, `cnpj`, `codigo`, `numero`, ...) são exceção estrutural, já
> reconhecida pelo verificador. `# noqa: BR1`/`# noqa: BR2` na linha para exceções legítimas.

### 5.2 Par obrigatório: contar + listar com paginação

```python
def contar(usuario_id, conn, busca=None) -> int:
    where, params = _filtros(usuario_id, busca)
    return conn.execute(
        f"SELECT COUNT(*) FROM tabela {where}", params
    ).fetchone()[0]

def listar(usuario_id, conn, busca=None, offset=0, limit=10) -> list:
    where, params = _filtros(usuario_id, busca)
    return conn.execute(
        f"{_SELECT_COLS} {where} ORDER BY campo_ordem, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()
```

Parâmetros com default preservam compatibilidade com chamadas sem paginação.

> **Regra BR12 (vinculante, verificada por `check_backend_conformance.py`):** todo `ORDER BY` de
> listagem paginada (`LIMIT ? OFFSET ?`) em `app/repositories/*.py` tem uma segunda coluna de
> desempate estável — normalmente `<alias>.id DESC` (ou `id DESC` sem alias), espelhando
> `auditoria.py` (`ORDER BY l.criado_em DESC, l.id DESC`) e `financeiro.py`
> (`ORDER BY t.data_vencimento DESC, t.id DESC`). Ordenar por uma única coluna não-única + `OFFSET`
> produz ordem instável entre páginas (linhas com valor igual podem repetir ou sumir ao paginar).
> Qualquer segunda coluna já conta como conforme — o verificador não exige especificamente `id`.
> Limitação conhecida (documentada no docstring do checker): `ORDER BY` montado via variável
> interpolada (ex.: `{_ORDER}` em `calendario.py`, que já tem 4 critérios de desempate) não é
> resolvido estaticamente e não é sinalizado. `# noqa: BR12` na cláusula para exceções legítimas.

### 5.3 Convenções gerais

- `fetchall()` para listas; `fetchone()` para busca singular
- `fetchone()` retorna `None` se não encontrado — verificar no service, não no repo
- `CURRENT_TIMESTAMP` nos campos `atualizado_em` via SQL, nunca via Python
- Soft-delete: `ativo = 0` / `ativo = 1` — nunca `DELETE` em registros de negócio
- `PRAGMA foreign_keys = ON` garantido pelo `database.py`; não repetir nos repos

---

## 6. Padrões do Service

### 6.1 Transações de escrita

```python
conn.execute("BEGIN IMMEDIATE")
try:
    repo.operacao(...)
    conn.commit()
except Exception:
    conn.rollback()
    raise
```

`BEGIN IMMEDIATE` em toda operação de escrita. Nunca no router, nunca no repository.

> **Regra BR5 (vinculante, verificada por `check_backend_conformance.py`):** em `app/services/*.py`,
> num arquivo que **já** usa `auditoria.registrar(` (o domínio "possui" trilha de auditoria), toda
> função de nível de módulo que faz `conn.commit()` de uma mutação de negócio também chama
> `auditoria.registrar(conn, usuario_id, ACAO, entidade, entidade_id, antes=..., depois=...)` no
> mesmo bloco, seguindo o padrão das funções vizinhas do arquivo. `# noqa: BR5` na linha do `def`
> para mutações que legitimamente não são "de negócio" — ex.: `identity.py::autenticar`, que só
> grava contagem de tentativa de login/bloqueio. O delimitador de bloco é `^def ` ou
> `^async def ` — ambas as formas de função de nível de módulo são cobertas.

> **Regra BR10 (vinculante, verificada por `check_backend_conformance.py`):** função de nível de
> módulo em `app/services/*.py` (só o diretório raiz — `app/services/implantacao/` é escopo da regra
> irmã `A3` de `check_python_conformance.py`) cujo texto — da linha `def` até a última linha do
> corpo, normalizado por whitespace — é **idêntico** em 2+ arquivos distintos de `services` deve ser
> extraída para um módulo comum (`app/services/_*_utils.py`) e importada, nunca copiada. Limiar: ≥4
> linhas não-vazias (o `def` conta); abaixo disso é glue trivial (ex.: `_conteudo_tem_texto`, 2
> linhas, fica de fora). Quando as cópias diferem só numa dependência (ex.: qual módulo de
> repositório é chamado), o helper compartilhado recebe essa dependência como parâmetro — ver
> `app/services/_texto_utils.py` (`normalizar_conteudo`/`conteudo_tem_texto`) e
> `app/services/_importacao_utils.py::buscar_existentes_por_titulo(chaves, conn, buscar_por_titulos)`.
> Comparação/agrupamento via `scripts/_dup_detect.py`. `# noqa: BR10` na linha do `def` ou no corpo
> para exceções legítimas.

> **Regra BR11 (vinculante, verificada por `check_backend_conformance.py`):** string passada como 1º
> argumento a `.execute(...)` em `app/repositories/*.py` (literal simples, triple-quoted ou f-string —
> o **texto-fonte**, normalizado por whitespace) idêntica entre 2+ arquivos **distintos** de
> `repositories` deve virar um helper compartilhado. Escopo estrito cross-file: duplicata **dentro do
> mesmo arquivo** não é violação BR11. Consultas triviais (< 40 caracteres normalizados, ex.:
> `f"{_SELECT} WHERE id = ?"`) ficam de fora — são estruturalmente idênticas em todo repo por design.
> Quando o SELECT-prefix difere entre os domínios (colunas/tabela), o helper recebe o prefixo como
> parâmetro — ver `app/repositories/_categorias.py` (`listar_paginado`/`listar_ativas_ordenadas`),
> usado por `financeiro.py` (categorias financeiras) e `pops.py` (categorias de POP). `# noqa: BR11`
> na linha da string para exceções legítimas.

### 6.2 Validação

- Formato e obrigatórios (o que só depende do que foi enviado) são validados **antes** do
  `BEGIN IMMEDIATE`.
- Conferência que lê o banco (o registro existe? já está em uso? ainda está ativo, pendente, sem
  assinatura?) é repetida **dentro** da transação, logo depois do `BEGIN IMMEDIATE`: outro pedido pode
  ter mudado o banco entre a conferência de fora e a abertura da transação. A conferência de fora
  pode ficar, para responder cedo. Dispensa: unicidade garantida por índice `UNIQUE` (a garantia é o
  `sqlite3.IntegrityError` traduzido, regra BR8) e existência de registro que o sistema nunca apaga
  (só inativa). O teste simula o outro pedido entre as duas conferências (itens 3.11 e 3.42 do
  painel "Backlog Achados de Uso"; item 1.6 do painel "Backlog Aprendizado Coevolutivo").
- A dispensa por índice `UNIQUE` é conferida por `tests/test_escrita_em_coluna_unica.py`: toda escrita
  (`INSERT` ou `UPDATE`) em coluna de índice único em `app/` está na tabela `_COBERTURA`, com o motivo de
  não chegar ao usuário como erro 500 (`sqlite3.IntegrityError` traduzido, valor conferido dentro da
  transação, valor gerado pelo sistema ou `NULL`). Escrita nova sem motivo reprova o teste (item 1.18 do
  mesmo painel).
- Efeito fora do banco (arquivo em disco, assinatura ICP-Brasil, gateway de pagamento, Meta) feito antes
  da transação não é desfeito por repetir a conferência dentro dela. O efeito é feito de modo que a recusa
  de dentro o desfaça: o arquivo novo é gravado num nome só daquele pedido e vai para o caminho final só
  depois da conferência; o arquivo antigo é apagado só depois do commit, com o nome lido dentro da
  transação, e nunca quando é o mesmo nome do novo. Quando o efeito não tem como ser desfeito (cobrança já
  criada no gateway, que não tem cancelamento), a conferência de dentro recusa, nada é gravado nem enviado,
  e o log registra o que ficou sem uso. O teste simula o outro pedido durante o efeito (item 1.29 do painel
  "Backlog Aprendizado Coevolutivo").
- O que foi lido antes do efeito e entra nele ou no que é gravado depois (o conteúdo do documento e o
  certificado na assinatura ICP-Brasil; o pagador, o valor, a descrição, o vencimento, o telefone e o
  modelo da mensagem na cobrança) é lido de novo dentro da transação e comparado com o que o efeito usou.
  Se mudou, a recusa segue a regra de cima (item 1.31 do mesmo painel).
- Sessão e papel lidos no início do pedido (`get_current_user` e `get_papel_usuario`, em
  `app/dependencies.py`) valem para o pedido inteiro e não são repetidos dentro da transação: são relidos
  do banco a cada pedido, e o pedido que começou antes de o papel mudar tem o mesmo efeito de um pedido
  terminado antes da mudança. Repetem o papel dentro da transação só as funções que mudam o próprio papel
  ou o acesso (`alterar_papel`, `transferir_administrador`, `desativar`) (item 1.24 do mesmo painel).
- Chamada de rede (gateway de pagamento, Brevo, Meta) nunca acontece com a transação de escrita aberta: o
  que precisa ficar gravado é confirmado antes e a chamada vem depois do commit; se a chamada falha, uma
  transação própria desfaz o que foi gravado para ela (o código de verificação não entregue é apagado). O
  teste confere `conn.in_transaction` dentro da chamada simulada (item 1.21 do mesmo painel).
- Toda escrita que vai ao banco fica entre `BEGIN IMMEDIATE` e `commit`/`rollback`, inclusive a escrita
  curta de um webhook ou de um processo de fundo: sem isso, o `sqlite3` abre sozinho uma transação comum
  na primeira escrita, e a leitura feita antes dela fica fora da trava. Quando a escrita depende de algo
  lido antes, a condição vai de novo dentro da transação (no `WHERE` do `UPDATE` ou numa releitura). O
  teste grava os comandos com `conn.set_trace_callback` e confere que nenhum `BEGIN` comum aparece (item
  1.22 do mesmo painel).
- O registro da auditoria (`log_auditoria` e `wapp_audit_log`) vai na mesma transação da mudança que ele
  registra; dentro de uma transação, use `audit_log.registrar_na_transacao`, que deixa o erro subir para o
  rollback desfazer a mudança junto. Exceção: o envio pelo dispatcher, que grava o `wamid` em transação
  própria antes do registro de envio (W-03, `app/whatsapp/dispatcher.py`) (item 1.27 do mesmo painel).
- `raise ValueError("mensagem legível ao usuário")` — o router exibe `str(e)` diretamente
- Campos obrigatórios: checar após `.strip()`
- Campos opcionais: normalizar string vazia para `None` antes de persistir

> **Regra BR14 (vinculante, verificada por `check_backend_conformance.py`):** em `app/services/` (com
> subpastas) e `app/whatsapp/`, a função que abre `BEGIN IMMEDIATE` e, antes dele, recusa (`raise`) num `if`
> que usa o que um repositório ou um `SELECT` leu (ou chama uma função que faz essa conferência) recusa
> também depois do `BEGIN`: um `raise` fora de bloco `except` ou a chamada a uma função que confere. Para as
> dispensas acima (registro que o sistema nunca apaga; unicidade por índice `UNIQUE` com o
> `sqlite3.IntegrityError` traduzido), `# noqa: BR14 — <motivo>` na linha do `if` apontado. Limites: a
> análise é por função (uma recusa de dentro vale para todas as conferências de fora da mesma função) e não
> segue chamada por objeto nem por parâmetro. O efeito fora do banco, a chamada de rede com a transação
> aberta, o `BEGIN` comum e a auditoria na mesma transação continuam conferidos pelos testes de cada função,
> sem checagem estática (item 1.20 do painel "Backlog Aprendizado Coevolutivo").

> **Regra BR15 (vinculante, verificada por `check_backend_conformance.py`):** toda coluna com nome
> terminado em `_cifrado`, `_cifrada`, `_cifrados` ou `_cifradas` citada em `app/migrations/*.sql` (fora de
> comentário `--`) está em `CAMPOS_MASCARADOS` (`app/services/auditoria.py`), para o valor cifrado nunca ir
> inteiro para a trilha de auditoria. Coluna cifrada nova entra na lista na mesma PR da migration. Escape:
> `-- noqa: BR15 — <motivo>` na linha da migration (itens 13.8 e 17.9 do Backlog QiON).

> **Regra BR8 (vinculante, verificada por `check_backend_conformance.py`):** toda captura de
> `sqlite3.IntegrityError` (em `app/services/*.py` ou `app/repositories/*.py`) traduz o erro em algo
> que chega ao usuário — o padrão dominante é `raise ValueError("mensagem amigável") from e` após o
> `conn.rollback()` (ex.: `pessoas.py`, `financeiro.py`, `pops.py`, `servicos.py`); resposta HTTP
> amigável direta no router e `return False`/`True` idempotente por design (índice único, comentado
> — ex.: `documento_aceites.py`) também são conformes. O que o verificador proíbe é o corpo
> literalmente `pass`: silenciar a violação de integridade sem traduzir nem propagar faz o dado
> desaparecer sem erro para ninguém. O checker é de arquivo único — não rastreia se um `raise` nas
> camadas superiores é "amigável o suficiente". `# noqa: BR8` na linha do `except` ou do `pass` para
> exceções legítimas.

### 6.3 Campos computados na listagem

Campos não armazenados no banco são adicionados pelo service, nunca pelo repository:

```python
def listar(usuario_id, conn, busca=None, offset=0, limit=10) -> list[dict]:
    rows = repo.listar(usuario_id, conn, busca=busca, offset=offset, limit=limit)
    ref_id = _buscar_referencia(usuario_id, conn)
    result = []
    for row in rows:
        d = dict(row)
        d["campo_calculado"] = (d["id"] == ref_id)  # ex.: is_ativa
        result.append(d)
    return result
```

### 6.4 Armazenamento de arquivos enviados por usuário (regra BR4, vinculante)

Upload de usuário (assinatura, logomarca, anexo etc.) **nunca** é gravado sob `app/static/` —
esse diretório é servido publicamente pelo nginx no VPS (`alias /opt/qion/app/static/`) e é
tratado como artefato de runtime pelo `.gitignore`, sem `chown` garantido após o primeiro
deploy. Gravar ali causa dois problemas: erro 500 por permissão quando o processo roda como
usuário não privilegiado (`qion`) após um redeploy autenticado como `root`, e exposição pública
de dado potencialmente sensível sem controle de acesso (risco de LGPD).

Padrão canônico:

- Diretório: sempre sob `pasta_quion()` (`app/sync/paths_frozen.py`), nunca
  `Path(__file__).parent.parent / "static" / ...`, calculado dentro de função, na hora do uso
  (ex.: `_pasta_uploads()` em `app/services/profissional.py`; regra BR16, abaixo).
- Entrega: sempre via rota `GET` autenticada com `FileResponse` e checagem de posse
  (dono do registro), retornando 404 quando o arquivo não pertence ao usuário — nunca pelo
  mount estático `/static`.
- Implementação de referência: `app/services/editor_imagens.py` (`pasta_contexto()`,
  `processar_upload()`, `resolver_caminho()`) e `app/routers/editor_imagens.py`
  (`GET /imagens/{contexto}/{arquivo}`).

Verificado por `check_backend_conformance.py` (regra BR4): falha o build se `app/services/*.py`
combinar os literais `"static"` e `"uploads"` numa expressão de `Path`. Usar `# noqa: BR4` com
justificativa para exceções legítimas.

> **Regra BR16 (vinculante, verificada por `check_backend_conformance.py`):** em `app/` (com subpastas),
> `pasta_quion()` e `caminho_banco()` são chamadas dentro de função, na hora do uso, nunca no import do
> módulo (corpo do módulo ou de classe, decorador, base de classe, valor padrão de parâmetro). A fixture
> autouse `_quion_data_dir_isolado` dos testes troca `QUION_DATA_DIR` depois do import; caminho calculado no
> import escapa do isolamento. Escape: `# noqa: BR16 — <motivo>` na linha da chamada (itens 17.35 e 17.46 do
> Backlog QiON).

> **BR7 (verificado, sem verificador próprio):** a pergunta "uploads de sistema (assinatura,
> logomarca, editor de imagens) também são cobertos, ou só uploads de registro de usuário?" foi
> investigada e a conclusão é que o escopo atual de BR4 já cobre 100% dos casos — todo código de
> gravação de upload do sistema vive em `app/services/*.py` (`editor_imagens.py`, `pdf_utils.py`,
> `pessoas_juridicas.py`, `profissional.py`), o mesmo glob que `check_br4()` varre, e todos já usam
> `pasta_quion()`. Não há gravação de arquivo em `app/routers/*.py` nem em `app/utils.py`. Nenhum
> verificador BR7 novo é necessário. Investigação registrada em
> `docs/analise_regras_validacao_conformidade.md § 9.4`.

---

## 7. Padrões de Template

### 7.1 `{dominio}/index.html` — página completa

```jinja2
{% extends "base.html" %}
{% import "partials/_macros/ui.html" as ui %}
{% block title %}Título da Seção{% endblock %}

{% block content %}
{% call ui.page_header("Título da Seção") %}
    <a href="/{prefixo}/nova" class="btn btn-primary">+ Novo Registro</a>
{% endcall %}

{% if request.query_params.get('ok') %}
<div class="alert alert-success">Operação realizada com sucesso.</div>
{% endif %}

<div class="card">
    <div class="search-bar">
        <label for="busca" class="sr-only">Buscar registros</label>
        <input type="search" id="busca" placeholder="Buscar por nome ou código..."
            aria-label="Buscar registros"
            hx-get="/{prefixo}/buscar"
            hx-trigger="input changed delay:300ms"
            hx-target="#tabela-{slug}"
            hx-indicator="#busca-indicador"
            hx-include="[name='page_size']"
            name="q"
            value="{{ q | default('') }}">
        <span id="busca-indicador" class="htmx-indicator" aria-hidden="true"></span>
        {# Limpar: sem onclick inline — hook canônico data-clear (ver §10). Variante ghost: não é destrutiva. #}
        <button type="button" class="btn btn-ghost" data-clear="#busca" aria-label="Limpar busca">Limpar</button>
    </div>
    <div id="tabela-{slug}" aria-live="polite">
        {% include "partials/{dominio}/lista.html" %}
    </div>
</div>
{% endblock %}
```

> **Limite da `.search-bar` (vinculante — regra CR4):** o snippet acima é o teto da
> `.search-bar`: um único `input#busca` + indicador + "Limpar". Se a lista precisar de
> **qualquer filtro adicional** (select de categoria, período, texto com `datalist` etc.),
> **não** acrescente controles dentro da `.search-bar` — troque a barra inteira pelo padrão
> `.filter-bar` (`docs/design_system.md` §"Barra de filtros"), em `<form id="form-filtros-{dominio}">`
> separado de forms de ação, com um `.filter-bar-group` + `.filter-label` por controle e
> "Limpar" cobrindo todos os campos. Exemplo real: `app/templates/documentos/index.html`.

> **Selects dinâmicos em `.filter-bar` (vinculante — regra CR5):** todo `<select>` de filtro cujas
> `<option>`s vêm de um loop Jinja sobre consulta ao banco é migrado para o padrão de
> busca-por-digitação; enum fixo em código (constante Python) usa `{# noqa: CR5 -- <motivo> #}` e
> permanece como `<select>` nativo. Ver `docs/design_system.md` §"Barra de filtros".

### 7.2 `partials/{dominio}/lista.html` — tabela + paginação

```jinja2
{% if objs %}
<div class="table-wrapper">
    <table class="table">
        <thead>
            <tr>
                <th>Campo Principal</th>
                <th>Campo Secundário</th>
                <th>Status</th>
                <th></th>
            </tr>
        </thead>
        <tbody>
            {% for obj in objs %}
            {% include "partials/{dominio}/linha.html" %}
            {% endfor %}
        </tbody>
    </table>
</div>
{% set _pag_url      = "/{prefixo}/buscar" %}
{% set _pag_target   = "#tabela-{slug}" %}
{% set _pag_include  = "#busca" %}
{% set _pag_base_url = "/{prefixo}/" %}
{% set _pag_q        = q | default('') %}
{% include "partials/paginacao.html" %}
{% else %}
<div class="empty-state">Nenhum registro encontrado.</div>
{% endif %}
```

### 7.3 `partials/{dominio}/linha.html` — `<tr>` individual (target do HTMX swap)

```jinja2
{% from "partials/_macros/ui.html" import ativo_badge %}
<tr id="{slug}-row-{{ obj.id }}">
    <td><strong>{{ obj.campo_principal }}</strong></td>
    <td>{{ obj.campo_secundario }}</td>
    <td>
        {% if obj.campo_calculado %}
        <span class="badge badge-success">Estado Especial</span>
        {% else %}
        {{ ativo_badge(obj.ativo) }}
        {% endif %}
    </td>
    <td>
        <div class="table-actions">
            <a href="/{prefixo}/{{ obj.id }}" class="btn btn-ghost btn-sm">Ver</a>
            {% if obj.ativo %}
            <a href="/{prefixo}/{{ obj.id }}/editar" class="btn btn-ghost btn-sm">Editar</a>
            {% if not obj.campo_calculado %}
            <button class="btn btn-ghost btn-sm"
                hx-post="/{prefixo}/{{ obj.id }}/desativar"
                hx-target="closest tr"
                hx-swap="outerHTML">Desativar</button>
            {% endif %}
            {% else %}
            <button class="btn btn-ghost btn-sm"
                hx-post="/{prefixo}/{{ obj.id }}/ativar"
                hx-target="closest tr"
                hx-swap="outerHTML">Ativar</button>
            {% endif %}
        </div>
    </td>
</tr>
```

**Regra (toggle):** o botão de toggle só é renderizado quando a ação é permitida pelas regras de
negócio. Nunca usar `disabled` — simplesmente não renderizar o elemento.

**Regra (status × ativo):** o booleano `ativo` usa `ui.ativo_badge(obj.ativo)`. Um campo de **status
enum** (ex.: `rascunho`/`finalizado`/...) **nunca** é exibido cru — usar `ui.status_badge(obj.status,
'<domínio>')` ou o filtro `{{ obj.status | fmt_status('<domínio>') }}` (domínios em
`jinja_filters._STATUS_LABELS`). O verificador `check_html_conformance.py` (H6b) acusa `{{ *.status }}`
sem `fmt_status`; exceções legítimas: `{# noqa: H6b #}`.

### 7.4 `{dominio}/detalhe.html` — visualização de registro

```jinja2
{% extends "base.html" %}
{% import "partials/_macros/ui.html" as ui %}

{% block content %}
{% call ui.page_header(obj.nome) %}
    {# Ordem canônica (design_system): Voltar/ghost → secundárias → destrutiva → PRIMÁRIA à direita.
       A ação primária do contexto (aqui: Vincular) fica por ÚLTIMO/à direita. #}
    <a href="/{prefixo}/?_anchor={slug}-row-{{ obj.id }}" class="btn btn-ghost">← Voltar</a>
    <a href="/{prefixo}/nova" class="btn btn-ghost">+ Novo Registro</a>
    <a href="/{prefixo}/{{ obj.id }}/editar" class="btn btn-secondary">Editar</a>
    {% if obj_excluivel %}
    <button class="btn btn-danger" data-modal-open="modal-excluir">Excluir</button>
    {% endif %}
    {# Ação principal de vínculo (quando aplicável) — à direita #}
    {% if obj.is_ativa %}
    <form method="post" action="/{prefixo}/{{ obj.id }}/desvincular">
        <button type="submit" class="btn btn-secondary">Desvincular</button>
    </form>
    {% else %}
    <form method="post" action="/{prefixo}/{{ obj.id }}/vincular">
        <button type="submit" class="btn btn-primary">Vincular</button>
    </form>
    {% endif %}
{% endcall %}

{% if request.query_params.get('ok') %}
<div class="alert alert-success">Operação realizada com sucesso.</div>
{% endif %}
{% if erro %}<div class="alert alert-error">{{ erro }}</div>{% endif %}

{# Seções de dados em cards #}
{% endblock %}

{% block extra_scripts %}
{% if obj_excluivel %}
<div id="modal-excluir" class="modal-overlay hidden" data-modal-close="modal-excluir">
    <div class="modal-box">
        <h3><i class="fa-solid fa-triangle-exclamation modal-icon-danger"></i>Excluir Registro</h3>
        <p>Esta ação desativará <strong>{{ obj.nome }}</strong>.</p>
        <div class="form-actions">
            <button class="btn btn-ghost" data-modal-close="modal-excluir">Cancelar</button>
            <form method="post" action="/{prefixo}/{{ obj.id }}/excluir">
                <button type="submit" class="btn btn-danger">Confirmar exclusão</button>
            </form>
        </div>
    </div>
</div>
{% endif %}
{% endblock %}
```

### 7.5 `{dominio}/form.html` — formulário único (novo e editar)

```jinja2
{% extends "base.html" %}
{% import "partials/_macros/ui.html" as ui %}
{% block title %}{% if obj %}Editar{% else %}Novo Registro{% endif %}{% endblock %}

{% block content %}
{% call ui.page_header("Editar" if obj else "Novo Registro") %}
    {% if obj %}
    <a href="/{prefixo}/nova" class="btn btn-primary">+ Novo Registro</a>
    {% endif %}
    <a href="{{ cancel_url }}" class="btn btn-ghost">← Voltar</a>
{% endcall %}

{% if erro %}<div class="alert alert-error">{{ erro }}</div>{% endif %}

<div class="card">
    <form method="post" action="{{ action_url }}">
        {# Campos do formulário #}
        <div class="form-actions">
            <a href="{{ cancel_url }}" class="btn btn-ghost">Cancelar</a>
            <button type="submit" class="btn btn-primary">Salvar</button>
        </div>
    </form>
</div>
{% endblock %}
```

**Regra:** `+ Novo Registro` só aparece no modo editar (`{% if obj %}`). No modo criação,
o usuário já está no formulário — o botão seria redundante.

---

## 8. Padrão de Navegação com Âncora (`_anchor`)

O módulo `app/static/js/modules/htmx.js` trata automaticamente o parâmetro `_anchor`:

1. Lê `?_anchor=X` da URL após o carregamento
2. Localiza `document.getElementById(X)`
3. Chama `scrollIntoView({ behavior: 'smooth', block: 'center' })`
4. Adiciona classe `row-highlight` (destaque visual temporário via CSS)
5. Remove `_anchor` da URL via `history.replaceState` — URL fica limpa

**Quando usar `_anchor`:**

| Ação do usuário | URL de destino |
|---|---|
| Salvar edição com sucesso | `/?ok=1&_anchor={slug}-row-{id}` |
| Clicar "← Voltar" no detalhe | `/?_anchor={slug}-row-{id}` |
| Clicar "← Voltar" no formulário de edição | via `cancel_url = f"/?_anchor={slug}-row-{id}"` |

**Requisito estrutural:** o `id` da `<tr>` em `linha.html` deve ser `{slug}-row-{{ obj.id }}`
para coincidir exatamente com o valor passado no `_anchor`.

---

### 8.1 Padrão de retorno com contexto preservado (`ret_page`/`ret_q`/`ret_{filtro}`/`ret_page_size`)

Quando um módulo permite chegar a `novo`/`editar` a partir de uma listagem paginada e/ou
filtrada, o cancelamento e o redirect pós-salvamento devem devolver o usuário exatamente à
página, aos filtros e ao tamanho de página em que ele estava — nunca resetar para `/`
"crua" (página 1, sem filtro, `page_size` padrão).

**Campos de retorno (prefixo `ret_`):** um por parâmetro de listagem que o módulo suporta —
tipicamente `ret_page` (int), `ret_q` (str), um `ret_{filtro}` por filtro de `.filter-bar`
(ex.: `ret_categoria_id`), e `ret_page_size` (int|None). Todos são opcionais: a ausência de
`ret_page` (ex.: acesso direto a `/{prefixo}/novo` sem vir de uma listagem) faz o
`cancel_url`/redirect cair de volta em `/{prefixo}/` sem querystring — comportamento
idêntico ao de hoje, sem regressão para quem não passa por uma lista antes.

**Mecânica:**
1. `get_novo`/`get_editar` recebem os `ret_*` como query params (`ret_page_size` como
   `int | None = Query(None)`, isento da BR3 pelo nome (§4.6), mesmo padrão de `page_size` em `index`/`buscar`)
   e os repassam ao template — tanto para popular os hidden fields quanto para compor
   `cancel_url` (sempre computado no router, nunca no template — regra §7.5).
2. `{dominio}/form.html` carrega os `ret_*` recebidos em hidden fields (`name="ret_page"`
   etc.) dentro do `<form>` de novo/editar, para que sobrevivam ao POST.
3. `post_novo`/`post_editar` leem os `ret_*` de volta (via `Form(...)` tipado, ou via
   `form.get(...)` manual se o handler já processa o form dessa forma) e os usam para
   compor o redirect de sucesso (`/{prefixo}/?ok=1&page=...&page_size=...&...&_anchor=...`)
   **e** para repassar de volta ao contexto do template no branch de erro de validação
   (`except ValueError`) — sem isso, corrigir um erro de formulário perde o contexto de
   retorno.
4. Os links que devolvem o usuário à lista — `novo`/`editar` (`+ Novo Registro`, `Editar` em
   `linha.html`) e qualquer ação equivalente somente-leitura que o módulo ofereça (ex.: `Ver`/
   `visualizar` em `documentos`/`pacientes`/`pessoas`/`agendamentos`/`pessoas_juridicas`/
   `identity/usuarios`, `Imprimir` em `pops`) — propagam `ret_page`/`ret_q`/`ret_{filtro}`/
   `ret_page_size` na querystring, lidos de `paginacao`/`q`/`{filtro}` do contexto da listagem —
   `paginacao.por_pagina` é a fonte correta para `ret_page_size` (é o tamanho de página
   **resolvido**, não o parâmetro cru). Como `linha.html` pode ser renderizado fora do contexto
   de uma listagem completa (ex.: resposta de um toggle HTMX que só passa `obj`), todo link que
   propaga `ret_*` deve usar `{% if paginacao is defined %}...{% endif %}` para não quebrar
   nesse caso.

**Nota de implementação (2026-08-20):** `ret_page`/`ret_q` já existiam informalmente em
`servicos.py` e `documentos.py` (só no fluxo de edição, sem `ret_page_size`) antes deste
padrão ser formalizado aqui. `pops.py` foi a primeira implementação completa (inclui
`ret_page_size` e cobre também o fluxo de criação).

**Rollout (2026-08-20, Lote 2):** o padrão completo (`ret_page`/`ret_q`/`ret_{filtro}`/
`ret_page_size`) está implementado em **9 routers**: `pops.py` (referência original) e os 8
routers que já tinham `ret_page`/`ret_q` informalmente — `atendimento.py`, `calendario.py`,
`documentos.py`, `pacientes.py`, `pessoas.py`, `pessoas_juridicas.py`, `prontuarios.py`
(fluxo de modelos) e `servicos.py`. Cada um estende o padrão já existente no próprio arquivo
(inline em Python, helper local, ou construção pura em Jinja via o filtro
`resolver_page_size` registrado em `app/jinja_filters.py`) — não força a criação de um
helper `_qs_retorno()` idêntico ao de `pops.py`. `documentos.py` tem o escopo mais amplo:
além de `visualizar`/`get_editar`/`post_editar`, as ações Finalizar/Reabrir/Remover/
Cancelar/Assinar ICP (que redirecionam de volta ao documento ou à lista) também propagam
`ret_page_size`. O segundo padrão informal de `ret_page`/`ret_q` em `documentos.py` (fluxo
de modelos de documento, `get_editar_modelo`/`post_editar_modelo`) não foi coberto neste
rollout — corrigido em lote posterior, ver histórico do arquivo. O fluxo "novo" de modelo
(`get_novo_modelo`/`post_novo_modelo`) não propaga `ret_page`/`ret_q`/`ret_page_size`
intencionalmente — mesmo tratamento aceito para `servicos.py` (só o fluxo de edição
preserva contexto de retorno). `financeiro.py` (`/financeiro/categorias/`) passou a
implementar o padrão em correção posterior a este rollout (helper local
`_qs_retorno_categorias()`/`_cancel_url_categorias()`, mesmo estilo de `pops.py`);
`/financeiro/transacoes/` também passou a implementar o padrão em correção posterior (helpers
`_qs_retorno_transacoes()`/`_cancel_url_transacoes_lista()`/`_cancel_url_transacoes_detalhe()`/
`_editar_url_transacoes()`) — módulo com 6 filtros (`q` + `tipo`/`status`/`categoria_id`/
`data_inicio`/`data_fim`) e um salto adicional (lista → detalhe → editar, não lista → editar
direto); o helper `_qs_retorno_transacoes()` aceita um parâmetro `prefixo` para gerar tanto a
querystring de volta à lista (nomes crus) quanto a de repasse entre detalhe e editar (nomes
`ret_*`). `/mensageria/fila/` também passou a implementar o padrão em correção posterior
(helpers `_qs_retorno_fila()`/`_cancel_url_fila_lista()`/`_cancel_url_fila_detalhe()`/
`_editar_url_fila()`) — mesma forma de 3 saltos (lista → detalhe → editar) de
`/financeiro/transacoes/`, com uma complicação adicional: o filtro `status` é multivalorado,
então `_qs_retorno_fila()` usa `urlencode()` sobre uma lista de tuplas em vez de concatenação
manual, o que lida nativamente com chaves repetidas; o redirect de sucesso de
`fila_editar_post`, que antes desta correção voltava para o detalhe, passou a voltar para a
lista (alinhado ao padrão do restante do rollout).

`pessoas.py` também tem um salto adicional (lista → detalhe → editar) análogo ao de
`/financeiro/transacoes/`/`/mensageria/fila/`: o link "Editar" dentro de
`pessoas/detalhes.html` não propagava `ret_page`/`ret_q`/`ret_page_size` — achado secundário
registrado durante a investigação de `/financeiro/transacoes/` (2026-08-21) e corrigido em
lote posterior. Diferente daqueles dois módulos, `pessoas.py` não tem filtros extras nem
ações de baixa/estorno/cancelamento, então a correção ficou restrita a uma variável `_editar_url`
computada em Jinja no próprio template (mesmo padrão já usado para `_back_url` no mesmo
arquivo), sem exigir um helper Python novo.

---

> **Nota:** o requisito estrutural desta seção (`id` de `<tr>` em `{slug}-row-{{ obj.id }}`) e o uso
> de `_anchor=` em "← Voltar" de páginas de registro já têm cobertura parcial automática via as
> regras `L2`, `L4` e `L5` de `check_html_conformance.py` (ver `docs/template_architecture.md` § 3)
> — não é uma regra 100% "só checklist manual". `L5` cobra `ret_*` em todo link literal de registro
> de lista paginada (`lista.html`/`linha.html` ou partial que inclui `partials/paginacao.html`) e, nos
> outros partials, só quando um link irmão no mesmo arquivo já propaga; o link que abre em nova aba
> fica fora (ver comentário da regra no código); se o router aceita e devolve `ret_*` continua
> dependendo de revisão manual.

---

## 9. Padrão de Toggle HTMX

| Aspecto | Padrão canônico |
|---|---|
| Atributo no botão | `hx-post="/{prefixo}/{id}/ativar"` (ou `/desativar`) |
| Target | `hx-target="closest tr"` |
| Swap | `hx-swap="outerHTML"` |
| Resposta do servidor | `<tr>` completo renderizado pelo partial `linha.html` |
| Erro de negócio no route | `except ValueError as e:` → guarda `str(e)`, re-renderiza `linha.html` e chama `aplicar_toast(resposta, erro=str(e))`; resposta `200`. Nunca `except ValueError: pass` puro |
| Registro não encontrado | `HTMLResponse("", status_code=204)` |
| Visibilidade condicional | Renderizado apenas quando a ação é permitida; **nunca** `disabled` |

---

## 10. Padrão de Busca + Paginação HTMX

| Aspecto | Padrão canônico |
|---|---|
| `id` do input de busca | `"busca"` |
| `name` do input | `"q"` |
| Trigger HTMX | `hx-trigger="input changed delay:300ms"` |
| Target | `hx-target="#tabela-{slug}"` |
| Route de busca | `GET /{prefixo}/buscar?q=&page=` — retorna apenas o partial |
| Rótulo do input | `aria-label="Buscar registros"` (+ `<label for="busca" class="sr-only">`) — A11y obrigatória |
| Tipo do input | `type="search"` |
| Botão Limpar | **hook `data-clear="#busca"`** (sem `onclick` inline); variante `btn-ghost` (não é destrutiva) |
| Indicador de carregando | `hx-indicator="#busca-indicador"` + `<span class="htmx-indicator">` |
| Anúncio de resultados | `#tabela-{slug}` com `aria-live="polite"` |
| Tamanho de página | `page_size` (query opcional, `int \| None = Query(None)`) validado via `resolver_page_size()` de `app/utils.py` — **nenhuma constante local**; opções `5/10/20/40/80/160/320`, padrão `5` (`PAGE_SIZE_PADRAO`) |
| Helper de contexto | `_ctx_lista()` compartilhado entre GET `/` e GET `/buscar` — recebe `page` **e** `page_size` |
| Variáveis do `paginacao.html` | `_pag_url`, `_pag_target`, `_pag_include`, `_pag_base_url`, `_pag_q` — o partial já injeta o `<select>` de tamanho de página automaticamente (via `PAGE_SIZE_OPCOES`, global Jinja); nenhum wiring adicional por tela |
| Preservar busca na paginação | `hx-include="#busca"` nos botões de página **e** no `<select>` de tamanho |
| Preservar tamanho de página no filtro/busca | Todo campo de filtro/busca (e qualquer `<div>` de auto-refresh, `hx-trigger="every ..."`) precisa de `[name='page_size']` no `hx-include` — verificado por CR6 em `check_html_conformance.py` |
| Recalcular página ao trocar tamanho | O `<select>` de "itens por página" (`partials/paginacao.html` e `partials/mensageria/chat_paginacao.html`) nunca reseta para a página 1: `data-primeiro-visivel` no `<select>` + listener `htmx:configRequest` global em `modules/htmx.js` enviam `primeiro_registro` (âncora do registro que estava visível) além de `page` (fallback). `paginar()` (`app/utils.py`), quando recebe `primeiro_registro`, calcula o **offset diretamente** (`offset = primeiro_registro - 1`, clampado a `[0, total-1]`) em vez de derivá-lo de `page` — o registro âncora vira sempre o primeiro item exibido, mesmo quando isso exige um offset que não é múltiplo de `por_pagina` (impossível de expressar só com número de página). `page`/`primeiro_registro` ausentes preservam 100% o comportamento tradicional (Próxima/Anterior/Primeira/Última, filtros, load inicial) |
| Push de URL no browser | `hx-push-url="{base}?page=N&q=...&page_size=N"` — URL reflete a página e o tamanho atuais (o `<select>` em si não define `hx-push-url` próprio; a URL só é atualizada na interação seguinte — ver `docs/design_system.md` § paginação) |

> **`hx-target` obrigatório em ação de lista (vinculante — regra CR9, Verificada: `check_cr9`):**
> todo elemento com `hx-get=` (campo de busca, `<select>`/botão de filtro, botões e `<select>` de
> `partials/paginacao.html`) declara `hx-target=` na **mesma tag** — sem isso a resposta é trocada
> no alvo implícito do HTMX (o próprio elemento ou o `innerHTML` dele), quase nunca o
> `#tabela-{slug}` pretendido. Única exceção: widgets que se **autocarregam**, cujo alvo implícito
> (o próprio elemento, via `hx-swap` sobre si) já é o correto — `hx-trigger` começando com
> `load`/`revealed`/`every` (carga lazy / polling) ou contendo `from:` (carga reativa a outro
> campo). Elemento com `hx-get` e **sem** `hx-trigger` nenhum ainda exige `hx-target` (o gatilho
> implícito é uma ação do próprio elemento, não um autocarregamento). Escape hatch: `noqa: CR9` na
> linha da tag. Verificado por `scripts/check_html_conformance.py` (regra CR9).

### 10.1 Hook canônico "Limpar busca" (sem JS inline)

Substitui o `onclick` legado (presente em ~7 listas) por um handler **delegado e reutilizável**, conforme
`docs/js_architecture.md` (comportamento em módulo, nunca inline). Implementado em `modules/forms.js` como
um listener único. `data-clear` aceita múltiplos seletores separados por vírgula — todos são limpos, e o
HTMX é redisparado a partir do **último campo cujo `hx-trigger` não contenha a palavra `changed`**
(varrendo a lista de trás para frente); se todos os campos tiverem `changed`, cai no último campo (mesmo
comportamento de antes). Isso evita que a guarda interna do HTMX (compara o valor atual do campo com o
último valor rastreado antes de decidir se dispara a requisição) descarte silenciosamente o disparo quando
o campo escolhido já estava vazio antes do clique — cenário comum quando a lista tem outros campos de
filtro independentes (`hx-trigger="change"` puro, sem guarda) que o usuário preencheu sem nunca tocar no
campo de busca textual. Por fim, os 2 eventos (`input`/`change`) são disparados no campo escolhido: cada
campo só reage ao que o seu próprio `hx-trigger` escuta, o outro é ignorado sem efeito colateral:

```js
// QiON.Forms — limpar campo(s) de busca/filtro e disparar o HTMX
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-clear]');
  if (!btn) return;
  const seletores = btn.dataset.clear.split(',').map((s) => s.trim()).filter(Boolean);
  const campos = seletores.map((sel) => document.querySelector(sel)).filter(Boolean);
  if (!campos.length) return;
  campos.forEach((campo) => { campo.value = ''; });
  const semChangedGuard = campos.slice().reverse().find((c) => {
    const trig = c.getAttribute('hx-trigger') || '';
    return !/\bchanged\b/.test(trig);
  });
  const gatilho = semChangedGuard || campos[campos.length - 1];
  gatilho.focus();
  htmx.trigger(gatilho, 'input');    // refaz a busca (campo de texto)
  htmx.trigger(gatilho, 'change');   // refaz a busca (select / input[type=date])
});
```

O cenário residual em que 2+ campos do escopo de `data-clear` têm **todos** `changed` no `hx-trigger`
(sem nenhum campo sem guarda para o algoritmo acima escolher) é auditado automaticamente pela regra `CR8`
de `scripts/check_html_conformance.py`. Escape hatch: `{# noqa: CR8 -- <motivo> #}` na mesma linha do
`data-clear`.

Pré-requisitos de CSS canônico (adicionar uma vez, se ausentes):
- `.sr-only` em `utilities.css` (rótulo acessível visualmente oculto, **sem** sair da árvore de
  acessibilidade — diferente de `.hidden`).
- `.htmx-indicator` (oculto por padrão; visível durante requisições HTMX) em `components.css`/`utilities.css`.

> Migração: ao adotar este padrão, trocar o `onclick` das listas existentes por `data-clear="#busca"`.

---

## 11. Checklist de Conformidade para Novos Módulos

### Estrutura

- [ ] Arquivos criados nos caminhos corretos: `routers/`, `services/`, `repositories/`, `templates/{dominio}/`, `templates/partials/{dominio}/`
- [ ] Router registrado em `app/main.py` com o `prefix` correto
- [ ] Link de navegação adicionado ao sidebar em `base.html`

### Router

- [ ] usa `resolver_page_size` (`app/utils.py`) — nenhuma constante de paginação local no router
- [ ] `_ctx_lista()` centraliza `contar + paginar + listar`, recebendo `page` e `page_size`
- [ ] `_extrair_dados_form()` normaliza todos os campos do formulário
- [ ] Formulário único compartilhado por `get_nova`/`post_nova` e `get_editar`/`post_editar`
- [ ] `cancel_url` injetado pelo router (nunca construído no template)
- [ ] Se o módulo é acessível a partir de uma listagem paginada/filtrada, `cancel_url` e o redirect pós-salvar preservam `ret_page`/`ret_q`/`ret_{filtro}`/`ret_page_size` quando presentes (§8.1)
- [ ] Redirect pós-edição inclui `?ok=1&_anchor={slug}-row-{id}`
- [ ] Routes de toggle retornam o partial `linha.html`, não redirect
- [ ] Routes de toggle capturam `ValueError` como `except ValueError as e:`, guardam `str(e)`, re-renderizam `linha.html` e chamam `aplicar_toast(resposta, erro=str(e))` — resposta `200`, **nunca** `except ValueError: pass` silencioso puro (exemplos: `app/routers/financeiro.py`, `app/routers/identity_usuarios.py`, `app/routers/pessoas_juridicas.py`, `app/routers/pops.py` — rotas `ativar`/`desativar`/`inativar`/`reativar`)
- [ ] Todos os redirects usam `status_code=303`
- [ ] Re-renders de erro usam `status_code=422`
- [ ] Re-render com erro devolve o que foi enviado (§4.5, "Volta com erro"); a rota entra em `tests/test_rotas_volta_com_erro.py`
- [ ] Query params opcionais de filtro recebidos como `str = ""` + `query_int_opcional` — nunca `int | None` (regra BR3, §4.6)
- [ ] Rota restrita por posse distingue 404 (não existe) de 403 (existe, não é o dono) — nunca colapsa os dois em `None`/404 genérico, salvo as exceções escritas do §4.7; botões/redirects para essa rota checam a mesma posse antes de apontar/encaminhar (§4.7)
- [ ] Recusa ao usuário com `raise ErroTela(mensagem, status)` — nunca `HTMLResponse("texto")`, `HTMLResponse(str(e))`, `PlainTextResponse("texto")` nem `JSONResponse({"erro": ...})` (regra BR13, §4.8)

### Repository

- [ ] `_filtros()` extrai lógica de WHERE reutilizável
- [ ] `normalize()` aplicado a campos de texto na busca; `LIKE` direto para códigos/datas
- [ ] Par `contar()` + `listar()` com parâmetros `busca=None, offset=0, limit=10`
- [ ] Soft-delete via `ativo = 0` — sem `DELETE` em registros de negócio
- [ ] `CURRENT_TIMESTAMP` nos `atualizado_em` via SQL

### Service

- [ ] Toda escrita usa `BEGIN IMMEDIATE` / `commit` / `rollback`
- [ ] Formato validado antes do `BEGIN IMMEDIATE`; conferência que lê o banco repetida dentro da transação (§6.2)
- [ ] Efeito fora do banco feito de modo que a recusa de dentro da transação o desfaça, ou registrado no log quando não há como desfazer (§6.2)
- [ ] Nenhuma chamada de rede com a transação de escrita aberta; nenhuma escrita fora de `BEGIN IMMEDIATE`; auditoria na mesma transação da mudança (§6.2)
- [ ] Ativar e desativar gravam o valor pedido pela rota, com o registro relido dentro da transação; pedido repetido não grava nem audita (§4.4)
- [ ] `raise ValueError("mensagem ao usuário")` para erros de negócio
- [ ] Campos computados adicionados no service, não no repository

### Templates

- [ ] `<tr id="{slug}-row-{{ obj.id }}">` em `linha.html`
- [ ] Botão toggle só renderizado quando a ação é permitida (sem `disabled`)
- [ ] `+ Novo Registro` no `page_header` do detalhe e do form de edição — ausente no form de criação
- [ ] Voltar no detalhe aponta para `/?_anchor={slug}-row-{id}`
- [ ] `cancel_url` no form usa `/?_anchor={slug}-row-{id}` na edição; `/` na criação
- [ ] `search-bar` com `id="busca"`, `name="q"`, `hx-trigger="input changed delay:300ms"`
- [ ] `.search-bar` contém **somente** o input de busca + indicador + Limpar; 2+ controles → `.filter-bar` em form próprio (regra CR4, §7.1)
- [ ] Select de filtro com opções vindas de consulta ao banco (loop Jinja) é migrado para o padrão de busca-por-digitação (regra CR5); enum fixo em código usa {# noqa: CR5 #}
- [ ] `.filter-bar` com 2+ campos de busca-por-digitação (name="q" reaproveitado para os próprios endpoints
      de sugestão): nenhum gatilho de refresh da lista (busca textual, hidden ids de filtro, paginação)
      usa hx-include apontando para o form inteiro — enumera explicitamente os campos reais + [name='page_size']
- [ ] Todo gatilho de filtro/busca/auto-refresh (hx-trigger="input changed..."/"change"/"every ...") inclui [name='page_size'] no hx-include quando a lista tem paginação configurável (regra CR6)
- [ ] `div#tabela-{slug}` envolve o include do partial
- [ ] Status enum exibido via `ui.status_badge`/`fmt_status` (nunca `{{ *.status }}` cru); `ativo` via `ui.ativo_badge`
- [ ] Grupos de ação na ordem canônica (Voltar/ghost → secundárias → destrutiva → primária à direita); **uma** primária por contexto

### Acessibilidade (WCAG AA)

- [ ] Input de busca com `aria-label` (e `<label for="busca" class="sr-only">`); `type="search"`
- [ ] Botão "Limpar" via `data-clear` (sem `onclick` inline), `aria-label="Limpar busca"`, variante `btn-ghost`
- [ ] `#tabela-{slug}` com `aria-live="polite"`; carregando via `hx-indicator`
- [ ] Imagens com `alt`; botões só-ícone com `aria-label`; foco visível (`:focus-visible`); `<h1>` único na página

### Qualidade

- [ ] `python scripts/check_conformance.py` retorna **0 violações**
- [ ] `pytest` mantém todos os testes passando
- [ ] Nenhum `onclick`/`<script>`/`style` estático introduzido (comportamento em módulos JS; estilo em CSS canônico)

---

## 12. Regras propostas (verificador pendente)

As regras abaixo foram propostas e documentadas como intenção de design, mas **ainda não têm
verificador** — não são "canônicas" no sentido de `docs/padroes_canonicos.md § 5` até ganharem
checagem executável. Roteiro de implementação em `docs/analise_regras_validacao_conformidade.md`.
**CR9** já foi implementada — virou regra vinculante (§10, Verificada: `check_cr9`). **BR12** já foi
implementada (Prompt 5/7) — virou regra vinculante (§5.2, Verificada: `check_br12`). **BR10/BR11**
implementadas no Prompt 6/7 (§6, Verificadas: `check_br10`/`check_br11`). **CR13** é **coberta por
`H18`** (Prompt 6/7) — sem verificador próprio, ver abaixo. **CR14** foi **implementada na Onda 4 do
backlog** (`check_cr14()` em `check_python_conformance.py`): não era sobre `_filtros_*` de repositório
(zero duplicata) nem "parsing de query params" — a família real é a de handlers de
importação/analisar (`post_importar_*_analisar`, 7 handlers em 6 routers) mais `buscar_modelos`, hoje
unificados atrás de `app/routers/_importacao.py` e `app/routers/_modelos.py`. Detalhe em
`docs/analise_regras_validacao_conformidade.md § 9 (CR14)`.

- **CR10** — ✅ **implementada na Onda 2 — sem verificador próprio.** Augusto decidiu o caminho
  genérico de toast (`X-Toast-*`), não `HX-Trigger: flashErro`. Mecanismo:
  - `app/static/js/modules/htmx.js` lê `X-Toast-Success`, `X-Toast-Warning` e `X-Toast-Error` no
    `htmx:afterRequest` **independente do status code** (uma resposta 2xx pode carregar
    `X-Toast-Error`/`X-Toast-Warning`). Mantém o fallback pro corpo JSON (`erro`/`detail`) só em
    respostas ≥400 sem `X-Toast-Error`, e a supressão do toast de erro quando há `HX-Retarget` no
    fluxo ≥400. O texto vem percent-encoded e é decodificado com `decodeURIComponent`.
  - `app/utils.py::aplicar_toast(response, *, sucesso="", aviso="", erro="")` — único ponto que seta
    os headers, percent-encodando via `quote()` (header não-ASCII quebra entre Starlette latin-1 e o
    cliente; mensagens pt-BR têm acento).
  - `HX-Trigger: flashErro` **eliminado** do repositório (3 emissores migrados para `X-Toast-Error`,
    listener inline + `<div id="flash-servicos">` removidos de `servicos/index.html`).

  Auditoria dos 49 `hx-post`/`hx-put`/`hx-delete` (24 templates): 8 pontos com `HX-Retarget`
  intocados; erro já entregue como JSON `erro`/`detail` em ≥400 é coberto pelo fallback do listener;
  os pontos de sucesso sem sinal e de erro engolido foram corrigidos com `aplicar_toast(...)` e
  mensagem específica ao verbo. Detalhe por categoria em
  `docs/analise_regras_validacao_conformidade.md § 9`.
- **CR13** — reuso obrigatório de partial de linha de tabela (`linha.html` ou equivalente) por
  domínio, em vez de HTML inline gerado em múltiplas rotas. **Coberta por `H18` — sem verificador
  próprio** (Prompt 6/7). Não é regra de arquivo único: é "a mesma estrutura de `<tr>` não pode
  estar escrita em 2+ arquivos do mesmo domínio", que é exatamente um caso de `H18` (bloco de HTML
  ≥10 linhas duplicado entre templates), filtrável por "ambos os arquivos no mesmo domínio de
  `app/templates/` e o span contém `<tr`". Verificação do Prompt 6/7 contra o repositório real: os
  únicos spans que batem esse filtro hoje são
  `partials/importacao/preview.html` ↔ `partials/importacao/resultado.html` (2 spans, domínio
  `importacao` — mesma tabela em duas etapas do fluxo de importação), já reconhecidos em
  `H18_ACK` como duplicação parametrizada (colunas/dados por etapa) a extrair sob `CR13`/`CR14` num
  prompt futuro. Não escrever `check_cr13()`. Medição do Prompt 4/7: dos 38 templates com
  `{% for %}` + `<tr>`, só 13 (34%) usam um partial `*linha*` via `{% include %}`; os outros 25
  escrevem o `<tr>` inline — o que **não** é duplicação se o arquivo é o único lugar que renderiza
  aquela linha.
- **CR14** ✅ — proibido duplicar o **corpo** de um handler de rota entre routers (a forma comum
  vira helper compartilhado). Implementada na Onda 4 do backlog: `check_cr14()` em
  `scripts/check_python_conformance.py` via `_dup_detect.dedupe_blocks` (corpo do handler,
  `min_lines=4`, `app/routers/*.py`, `# noqa: CR14`). A hipótese original ("lógica de filtro entre
  rotas") não tinha lastro — a família real era a de importação/analisar. Ver
  `docs/analise_regras_validacao_conformidade.md § 9 (CR14)`.

*(Nota: a proposta original da matriz também incluía "CR12 — `<select>` estático com ≥10 opções usa
`data-tomselect`"; essa regra foi **abandonada** por decisão de Augusto — dependia de uma premissa
inválida, TomSelect nunca foi vendorizado no projeto (ver regra `CR5` acima). Não incluir CR12 em
nenhuma forma, nem como proposta.)*
