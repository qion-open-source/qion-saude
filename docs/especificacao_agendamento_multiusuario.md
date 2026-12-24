# Especificação Técnica: Suporte Multiusuário na Agenda/Calendário (`/atendimento`)

**Versão:** 2.0 — 2026-07-09 (revisão da v1.0 anexada pelo usuário; base: QiON 1.24.6, migrations até 051)
**Documento complementar:** `docs/especificacao_identity_multiusuario.md` (papéis, RBAC, `usuario_id_visibilidade`) — esta especificação **depende** daquela e não a substitui.
**Migration:** nenhuma necessária — todas as colunas usadas já existem (`profissional.especialidade`, `profissional.identidade`, `usuario_horarios`).

> **Nota de revisão:** a v1.0 continha três referências a colunas/campos inexistentes no schema atual (`profissional.identidade_tipo`/`identidade_numero`, campo de foto) e propunha um parâmetro (`profissional_id`) que colide em significado com o vocabulário já usado no projeto (`usuario_id_responsavel`). Esta revisão corrige esses pontos com base na leitura direta do código (`app/routers/atendimento.py`, `app/repositories/profissional.py`, `app/migrations/001_identity.sql`, `034_profissional.sql`) e sinaliza uma **decisão arquitetural pendente** (§4) que a v1.0 não tornava explícita: a feature descrita conflita com o comportamento de visão consolidada já implementado para `administrador`/`colaborador`.

> **Nota (10/12/2026, item 24.134):** as menções a `{# js-exempt: jinja2-vars #}` e ao `<script>` inline de
> `calendario.html` (Arquivos de referência, §8.2 e o passo de validação) descrevem o código de antes do item 24.120.
> Desde então não há exceção `js-exempt` (`docs/js_architecture.md`, J2): o código da agenda está em
> `app/static/js/pages/agendamentos-calendario.js`, e os valores do servidor vêm de
> `<script type="application/json" id="dados-agendamentos-calendario">`.

---

## 1. Contexto e Motivação

Com o modelo multiusuário (`administrador`, `profissional`, `colaborador` — `docs/especificacao_identity_multiusuario.md` §4), o calendário de agendamentos (`/atendimento`) hoje tem um problema de escopo para clínicas com múltiplos profissionais:

* O grid de expediente (`slotMinTime`/`slotMaxTime` e hachura de horário de trabalho, vinda de `usuario_horarios`) é uma propriedade **de um único profissional**, não da clínica.
* Renderizar agendamentos de vários profissionais no mesmo grid, com hachura de expediente de apenas um deles, gera poluição visual e ambiguidade no `dateClick` (em nome de qual profissional o novo agendamento seria criado?).

**Estado atual do código (confirmado em `app/routers/atendimento.py` e `app/dependencies.py:113-118`):** `administrador`/`colaborador` já veem uma agenda — mas é uma visão **consolidada** de todos os profissionais no mesmo grid (`usuario_id_visibilidade` retorna `None` para esses papéis, e `repo.listar_agendamentos(None, ...)` não filtra por dono). O expediente de fundo (`fundo_eventos`, linha 131) usa sempre `usuario_id = Depends(get_current_user)` — ou seja, mostra o **próprio** expediente de quem está logado, não o de um profissional selecionado. Isso significa que, hoje, um administrador que não é profissional vê agendamentos de todos, mas nenhuma hachura de expediente (ou a hachura errada, se ele também tiver um registro em `profissional`).

Esta especificação **não é uma correção de um bug isolado** — é a introdução de um modelo de visualização alternativo (agenda de um profissional por vez, selecionável) que substituiria esse comportamento consolidado. Ver decisão obrigatória em §4 antes de implementar.

---

## 2. Arquivos de referência (leia primeiro)

* `app/routers/atendimento.py` — rotas `index` (L37), `eventos_json` (L82), `fundo_eventos` (L131), `get_novo`/`post_novo` (L185/221). **Ordem de declaração das rotas literais (`/slots`, `/relatorio`, `/relatorio/buscar`) antes de `/{agendamento_id}` (L412) é proposital** — ver §7.1.
* `app/dependencies.py:113-118` — `usuario_id_visibilidade` (visão consolidada vs. escopo próprio).
* `app/services/profissional.py` — `listar_ativos` (L19), `resolver_usuario_responsavel` (L23) — já resolve "profissional dono do registro" a partir do formulário; reutilizar vocabulário, não duplicar.
* `app/repositories/profissional.py:14-23` — `listar_ativos()`: hoje retorna **apenas** `usuario_id, nome_completo`. Precisa ser estendida (não recriada) para incluir `especialidade`, `identidade`.
* `app/migrations/034_profissional.sql` — `profissional` tem coluna única `identidade TEXT` (ex.: `"CRO-MG 12345"` como texto livre já formatado pelo próprio profissional). **Não existem** colunas `identidade_tipo`/`identidade_numero`, nem qualquer coluna de foto/avatar em `usuarios`, `pessoas` ou `profissional` (confirmado em `001_identity.sql`, `002_pessoas.sql`, `034_profissional.sql`).
* `app/migrations/001_identity.sql:15-28` — `usuario_horarios` (`dia_semana`, `hora_inicio`, `hora_fim`, `duracao_padrao_minutos`).
* `app/templates/atendimento/agendamentos/calendario.html` — template atual, já usa `{# js-exempt: jinja2-vars #}` para o `<script>` inline (exceção documentada em `docs/js_architecture.md` J2) — preservar o marcador em qualquer novo trecho JS com variáveis Jinja2.
* `app/templates/atendimento/agendamentos/form.html:36-46` — select `usuario_id_responsavel`, já usado quando `papel != 'profissional'`; `get_novo` (router) hoje **não** aceita esse valor via query string para pré-seleção.
* `app/utils.py` — `nome_proprio`, `eh_dono_ou_gestor`, `fmt_cnpj`, `fmt_data`: local canônico dos helpers de formatação cross-cutting; o novo helper de nome curto deve morar aqui.
* `app/static/css/components.css` — já define `.card` (reutilizar na tela de seleção em vez de criar componente novo).

---

## 3. Diagnóstico — pontos que a v1.0 não verificou

1. **`eh_dono_ou_gestor` já é aplicado** em `/atendimento/{agendamento_id}` (L423), `/{agendamento_id}/mover` (L597) e demais rotas de detalhe/ação — a validação de propriedade no drag-and-drop/resize que a v1.0 listava como item de checklist **já existe**, com o profissional dono resolvido por `ag["usuario_id"]`. Nenhuma ação nova é necessária aqui além de garantir que `usuario_id_agenda` (§7) não seja usado no lugar dessa checagem.
2. **`svc_prof.listar_ativos()` já existe e já é usado** em `/atendimento/novo` para popular o seletor "Profissional responsável" (`form.html:41`). A tela de seleção de agenda (§6) deve **reaproveitar essa mesma função** (estendida com `especialidade`/`identidade`), não criar uma nova consulta redundante como a v1.0 propunha no item de checklist.
3. **Não existe coluna de foto/avatar** em nenhuma tabela do domínio de identidade. "Exibir foto" (v1.0, §3.1) não é implementável sem uma migration nova e um fluxo de upload — fora do escopo mínimo desta feature. Ficou apenas avatar com iniciais (via o novo helper `formatar_nome_curto`, reaproveitando as duas primeiras iniciais).
4. **`profissional.identidade` é um campo único de texto livre**, não uma composição de tipo+número. Os exemplos da v1.0 eram inclusive inconsistentes entre si (`CRO-MG 12345` em §3.1 vs. `CROMG 12345` em §4.1) — não há "formatação" a aplicar: o valor já é exibido como o profissional o digitou.
5. **Vocabulário do parâmetro:** a v1.0 usa `profissional_id` para um valor que, na prática, é sempre um `usuario_id` (a query em `listar_ativos` seleciona `p.usuario_id`, não `profissional.id`). Nomear a variável `profissional_id` cria risco real de alguém futuramente fazer `WHERE profissional.id = :profissional_id` em vez de `WHERE profissional.usuario_id = :profissional_id`. Esta revisão renomeia para `usuario_id_agenda` em todo o documento, alinhado ao padrão já estabelecido (`usuario_id_responsavel`, `usuario_id_visibilidade`, `usuario_id_sessao`).
6. **Ordem de rotas:** o FastAPI/Starlette casa rotas por formato de path, não por tipo do parâmetro — se `/atendimento/selecionar-profissional` for declarada **depois** de `/{agendamento_id}` (L412), toda requisição a ela cai no handler de detalhe e retorna **422** (falha de conversão de `"selecionar-profissional"` para `int`), nunca chegando ao handler correto. O próprio arquivo já evita esse problema para `/slots`, `/relatorio` etc., declarando-as antes de `/{agendamento_id}`; a nova rota deve seguir o mesmo padrão (ver §7.1).

---

## 4. Decisão arquitetural pendente (D1 — confirmar antes de implementar)

A v1.0 assume implicitamente que a visão consolidada atual (`usuario_id_visibilidade` → `None` → todos os agendamentos no mesmo grid) será **substituída** pelo modelo de "uma agenda de cada vez, com seletor". Isso é uma mudança de comportamento visível para todo `administrador`/`colaborador` já em uso — não é aditiva.

| Opção | Descrição | Impacto |
|---|---|---|
| **A — Substituir** (implícito na v1.0) | `administrador`/`colaborador` deixam de ver o grid consolidado; sempre selecionam um profissional (Cenário A/B de §5) | Perde a visão "todos ao mesmo tempo" para quem já depende dela hoje |
| **B — Manter apenas o consolidado** | Não implementar esta feature; resolver a poluição visual por outro meio (ex.: cor por profissional, filtro por checkbox no mesmo grid) | Não resolve a ambiguidade do `dateClick` nem a hachura de expediente |
| **C — Adicionar como alternativa** (recomendado) | Mantém o grid consolidado como padrão ("Todos") e adiciona a seleção por profissional (`usuario_id_agenda`) como um **filtro opcional**, com "Todos" sendo mais uma opção no `/atendimento/selecionar-profissional` | Preserva 100% do comportamento atual; maior esforço (grid precisa suportar os dois modos) |

**Recomendação:** opção C, por preservar compatibilidade total com o uso corrente (guardrail padrão do projeto — `docs/especificacao_identity_multiusuario.md` §13: "regressão zero para o uso mono-usuário atual" se estende, por analogia, ao uso multiprofissional já em produção). Esta especificação está redigida assumindo a opção **A** (fiel à intenção original da v1.0), mas **todo o texto abaixo deve ser reconsiderado se a decisão for C** — nesse caso, `eventos_json`/`fundo_eventos` precisam aceitar `usuario_id_agenda` **opcional** (mantendo o fallback ao comportamento de `usuario_id_visibilidade` quando ausente), em vez de torná-lo obrigatório.

**Ação:** confirmar com o usuário qual opção antes do lote de implementação de backend (§7).

---

## 5. Regras de Negócio e Controle de Acesso

### 5.1 Identificação do Profissional Ativo

* **Usuário `profissional`:**
  * Sempre acessa diretamente a própria agenda (`usuario_id_agenda = current_user.id`).
  * Não vê seletor nem botão de voltar.

* **Usuários `administrador` e `colaborador`:**
  * **Cenário A (apenas 1 profissional ativo/agendável no sistema):** seleção automática, sem tela intermediária.
  * **Cenário B (2 ou mais profissionais ativos/agendáveis):**
    * Acesso a `/atendimento` sem o parâmetro `usuario_id_agenda` redireciona para `/atendimento/selecionar-profissional`.
    * A URL da agenda aceita `?usuario_id_agenda=X`.

"Profissional ativo/agendável" = linha em `profissional` com `ativo = 1` **e** `usuarios.ativo = 1` — exatamente o filtro já aplicado por `repo.listar_ativos()` (`app/repositories/profissional.py:14-23`).

---

## 6. Fluxo de Seleção (`/atendimento/selecionar-profissional`)

Exibido quando `administrador`/`colaborador` acessam a agenda e há 2+ profissionais agendáveis (ou navegam explicitamente pelo botão "Voltar").

### 6.1 Interface

* **Título:** "Selecionar Agenda Profissional".
* **Grid de cards** (reutilizar componente `.card` de `components.css`, não criar classe nova):
  * Avatar com iniciais (helper `formatar_nome_curto`, §9 — primeira letra do primeiro e do último nome), Nome Completo, Especialidade (`profissional.especialidade`) e Registro (`profissional.identidade`, exibido como texto livre, ex.: `CRO-MG 12345`, sem processamento adicional).
  * **Sem foto** — não há coluna de imagem no schema atual (§3.3); se o produto quiser suportar foto de perfil no futuro, é uma migration + fluxo de upload à parte, fora deste escopo.
  * Clique no card → `/atendimento?usuario_id_agenda=<usuario_id>`.

---

## 7. Alterações no Backend (`app/routers/atendimento.py`)

### 7.1 Nova rota — atenção à ordem de declaração

`GET /atendimento/selecionar-profissional` deve ser declarada **antes** de `/{agendamento_id}` (linha 412 hoje) — por exemplo, logo após `relatorio/buscar` (linha ~410). Caso contrário, toda chamada retorna 422 (§3.6). Este é o mesmo motivo pelo qual `/slots`, `/pacientes/buscar`, `/servicos/buscar*`, `/relatorio*` e `/novo` já vêm antes de `/{agendamento_id}` no arquivo atual — seguir o padrão existente, não é uma regra nova.

### 7.2 Lógica do handler `GET /atendimento` (`index`, L37)

1. Obter profissionais ativos/agendáveis via `svc_prof.listar_ativos(conn)` (estendida, §7.4) — mesma função já usada em `/atendimento/novo`.
2. Determinar `usuario_id_agenda`:
   * `papel == 'profissional'` → `usuario_id_agenda = usuario_id` (da sessão).
   * `papel in ('administrador', 'colaborador')`:
     * 1 profissional cadastrado → seleciona automaticamente.
     * ≥ 2 profissionais → lê query `usuario_id_agenda`; se ausente/inválido (não está na lista de ativos), redireciona (`303`) para `/atendimento/selecionar-profissional`; se válido, usa o valor.
3. Buscar dados do profissional (`nome_completo`, `especialidade`, `identidade`) via a função estendida de `listar_ativos` (ou uma busca pontual por `usuario_id`, se a listagem completa for custosa — decisão de implementação, não de especificação).
4. Buscar `usuario_horarios` **do profissional selecionado** (`usuario_id_agenda`, não mais implicitamente do usuário logado) para `slotMinTime`/`slotMaxTime`/`duracao_por_dia` — isso corrige `_duracao_por_dia` (L31), que hoje recebe `usuario_id` (sessão) e passa a receber `usuario_id_agenda`.
5. Passar ao template: `profissional_ativo` (dto com `id`, `nome_formatado` via `formatar_nome_curto`, `identidade`), `exibir_btn_voltar` (booleano: admin/colaborador **e** ≥ 2 profissionais).

### 7.3 Endpoints de eventos do FullCalendar

* `GET /atendimento/eventos?start=...&end=...&usuario_id_agenda=X` (L82) — filtrar `repo.listar_agendamentos` por `usuario_id_agenda` em vez de `usuario_id_visibilidade` (sujeito à decisão D1 — se opção C, `usuario_id_agenda` fica opcional e mantém o fallback atual quando ausente).
* `GET /atendimento/fundo-eventos?start=...&end=...&usuario_id_agenda=X` (L131) — trocar `usuario_id: int = Depends(get_current_user)` (usado hoje para buscar `usuario_horarios`) pelo `usuario_id_agenda` recebido por query, com validação de que o valor pertence à lista de profissionais ativos (mesma checagem de `resolver_usuario_responsavel`, `app/services/profissional.py:23`, para não aceitar um `usuario_id` arbitrário vindo do cliente).

### 7.4 Extensão de `listar_ativos` (não criar nova função)

`app/repositories/profissional.py:14-23` — adicionar `p.especialidade, p.identidade` ao `SELECT`:

```sql
SELECT p.usuario_id, pe.nome_completo, p.especialidade, p.identidade
FROM profissional p
JOIN usuarios u ON u.id = p.usuario_id
JOIN pessoas pe ON pe.id = u.pessoa_id
WHERE p.ativo = 1 AND u.ativo = 1
ORDER BY pe.nome_completo
```

Consumidores existentes (`form.html:41`, que só usa `usuario_id`/`nome_completo`) não quebram — colunas extras são ignoradas onde não usadas.

### 7.5 `GET /atendimento/novo` — pré-seleção do profissional

`get_novo` (L185) hoje não aceita nenhum parâmetro para pré-selecionar `usuario_id_responsavel` — o `dateClick` da v1.0 dependia disso. Adicionar parâmetro de query opcional `usuario_id_responsavel: int = 0` (mesmo nome do campo do formulário, não um novo termo) e usá-lo para popular `dados["usuario_id_responsavel"]` quando presente e pertencente à lista de `profissionais` ativos — mesma validação de `resolver_usuario_responsavel`.

---

## 8. Ajustes no Template Jinja2 (`calendario.html`)

### 8.1 Cabeçalho fixo

```html
{# Formatação do título: Agenda - Nome curto + Registro (texto livre, sem processamento) #}
{% set titulo_agenda = "Agenda - " ~ profissional_ativo.nome_formatado %}
{% if profissional_ativo.identidade %}
    {% set titulo_agenda = titulo_agenda ~ " " ~ profissional_ativo.identidade %}
{% endif %}

<div class="agenda-sticky-header">
    {% call ui.page_header(titulo_agenda) %}
        {% if exibir_btn_voltar %}
            <a href="/atendimento/selecionar-profissional" class="btn btn-ghost">← Voltar</a>
        {% endif %}
        <a href="/atendimento/relatorio{% if profissional_ativo %}?usuario_id_agenda={{ profissional_ativo.id }}{% endif %}" class="btn btn-ghost">Relatório</a>
        <a href="/atendimento/novo{% if profissional_ativo %}?usuario_id_responsavel={{ profissional_ativo.id }}{% endif %}" class="btn btn-primary">+ Novo agendamento</a>
    {% endcall %}
</div>
```

Nota: o link de "Relatório" usa `usuario_id_agenda` (contexto de visualização), o de "+ Novo agendamento" usa `usuario_id_responsavel` (campo real do formulário de criação) — são conceitos relacionados mas não idênticos; não colapsar em um único nome de parâmetro.

### 8.2 Script JavaScript — alterações pontuais, não reescrita

O `<script>` inline atual (`calendario.html`, já com `{# js-exempt: jinja2-vars #}`) permanece **integralmente** como está — mini-calendário, toast, foco pós-redirect, `eventDrop`/`eventResize`, `eventClick` — com exatamente três alterações:

1. Nova constante `const USUARIO_ID_AGENDA = {{ profissional_ativo.id }};` junto de `DATA_INICIAL`/`DURACAO_POR_DIA`.
2. As duas URLs de `fetch` (`/atendimento/eventos` e `/atendimento/fundo-eventos`) passam a incluir `&usuario_id_agenda=' + USUARIO_ID_AGENDA`.
3. `dateClick` passa a redirecionar para `/atendimento/novo?usuario_id_responsavel=' + USUARIO_ID_AGENDA + '&inicio=...&fim=...'` (nome do parâmetro alinhado a §7.5).

Nenhuma outra linha do script deve ser tocada — preservar o comentário `js-exempt` e a estrutura atual do arquivo, conforme `docs/js_architecture.md` (regra J2).

---

## 9. Helper de Formatação de Nome (`app/utils.py`)

Não existe hoje nenhuma função equivalente no projeto (verificado por busca em `app/`). Adicionar em `app/utils.py`, ao lado de `nome_proprio`/`fmt_cnpj`:

```python
def formatar_nome_curto(nome_completo: str) -> str:
    """Primeiro nome + último sobrenome: 'Claudia Valerio de Souza' -> 'Claudia Souza'.

    nome_completo já vem title-cased de `pessoas.nome_completo` (normalizado por
    `nome_proprio` na entrada) — esta função só recorta, não reformata capitalização.
    """
    partes = (nome_completo or "").strip().split()
    if not partes:
        return ""
    if len(partes) == 1:
        return partes[0]
    return f"{partes[0]} {partes[-1]}"
```

---

## 10. Checklist de Implementação e Impacto

1. **Backend / Serviço:**
   * Estender `app/repositories/profissional.py::listar_ativos` com `especialidade`, `identidade` (§7.4) — reaproveitar, não duplicar.
   * `usuario_id_agenda` em `eventos_json`/`fundo_eventos`, validado contra a lista de ativos (§7.3).
   * `_duracao_por_dia` passa a receber `usuario_id_agenda` em vez de assumir o usuário da sessão (§7.2 item 4).
   * `usuario_id_responsavel` como query param opcional em `get_novo` (§7.5).
   * Adicionar `formatar_nome_curto` em `app/utils.py` (§9).

2. **Novas Rotas / Templates:**
   * `GET /atendimento/selecionar-profissional`, declarada **antes** de `/{agendamento_id}` (§7.1 — requisito de ordem, não opcional).
   * Template `atendimento/selecionar_profissional.html`, usando macros do UI Kit (`ui.page_header`) e `.card` de `components.css` (§6.1).

3. **Validação e Integridade:**
   * A checagem de dono em `eventDrop`/`eventResize` (`/atendimento/{id}/mover`) **já existe** (`eh_dono_ou_gestor`, `app/routers/atendimento.py:597`) — nenhuma ação nova aqui, apenas confirmar que `usuario_id_agenda` não é usado como substituto dessa checagem em nenhum ponto novo.
   * `python scripts/check_conformance.py` ao final — atenção especial ao check JS (`js-exempt` preservado) e ao check HTML (macro `page_header`, sem `<style>`/`<script>` solto na nova tela de seleção).

4. **Decisão prévia obrigatória:**
   * Confirmar D1 (§4) — substituição total (A) vs. filtro opcional sobre a visão consolidada (C, recomendado) — antes de iniciar o lote de backend.

---

## 11. Testes recomendados (pytest)

* `usuario_id_agenda` ausente + 1 profissional ativo → seleção automática, sem redirect.
* `usuario_id_agenda` ausente + 2+ profissionais ativos → redirect 303 para `/atendimento/selecionar-profissional`.
* `usuario_id_agenda` presente mas não pertencente à lista de ativos → mesmo redirect (não deve renderizar agenda de usuário inválido/inativo).
* `papel == 'profissional'` sempre ignora `usuario_id_agenda` da query e usa o próprio `usuario_id` (mesmo se outro valor for passado manualmente na URL).
* `fundo_eventos` retorna hachura de expediente do `usuario_id_agenda` selecionado, não do usuário logado, quando os dois são diferentes (caso administrador não-profissional visualizando agenda de um profissional).
* `GET /atendimento/novo?usuario_id_responsavel=X` pré-seleciona o campo no formulário quando `X` é um profissional ativo válido.

---

## 12. Critérios de Aceite

* [ ] `administrador`/`colaborador` com 2+ profissionais são redirecionados para seleção ao acessar `/atendimento` sem parâmetro.
* [ ] `profissional` nunca vê seletor nem botão "Voltar", independentemente de parâmetros na URL.
* [ ] Hachura de expediente (`fundo-eventos`) corresponde ao profissional cujo agendamento está sendo exibido, não ao usuário logado.
* [ ] `pytest` verde e `python scripts/check_conformance.py` saída 0.
* [ ] D1 confirmada e registrada neste documento antes do merge (mover de "pendente" para "confirmada — implementar conforme §4").

---

## 13. Guardrails

* Escopo mínimo — não alterar `eventDrop`/`eventResize`/mini-calendário além do estritamente descrito em §8.2.
* Não introduzir `profissional_id` como nome de parâmetro em nenhum ponto novo — usar `usuario_id_agenda` (visualização) ou `usuario_id_responsavel` (autoria de registro), conforme o caso.
* Preservar 100% do comportamento de `profissional` (regressão zero — mesmo princípio de `docs/especificacao_identity_multiusuario.md` §13).
* Em ambiguidade real (D1 não confirmada), perguntar antes de implementar o backend.
* Seguir `docs/design_system.md`/`docs/template_architecture.md` na nova tela de seleção (botões, `.card`, macros — sem CSS/JS solto no template).
