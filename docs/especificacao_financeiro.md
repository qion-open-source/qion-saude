# Especificação Técnica e Funcional — Módulo Financeiro QiON (v2.0 revisada)

> Revisão da especificação original (2026-07-14), corrigida e ancorada no código real do repositório
> (`app/migrations/`, `app/database.py`, `app/services/auditoria.py`, `docs/especificacao_crud_lista_gerenciavel.md`).
> Prompt executável correspondente: `docs/archive/prompt_modulo_financeiro.md`.

---

## 1. Visão Geral e Princípios

O Módulo Financeiro do QiON é desenhado sob um único pilar: **máxima simplicidade operacional**. O objetivo é permitir que recepção (colaborador) e gestor (administrador) controlem o caixa do consultório/clínica em poucos cliques, sem conhecimento contábil.

Princípios norteadores:

* **Sem plano de contas complexo** — categorias simples em lista gerenciável (ex.: *Atendimentos*, *Insumos*, *Contas Fixas*).
* **Sem tabelas de preços por convênio** — atendimentos de operadoras não exigem digitação nem manutenção de preços TUSS/TISS; o recebimento é por **Lote da Operadora**.
* **Fluxo de caixa direto** — uma única tabela base (`transacoes_financeiras`) para todas as receitas e despesas.
* **Automação de comissões** — lançamento automático do repasse do profissional quando a receita (particular ou lote) é liquidada.
* **Conformidade canônica** — o módulo nasce dentro dos padrões vinculantes do projeto (`docs/padroes_canonicos.md`, CRUD lista gerenciável, auditoria, RBAC multiusuário).

---

## 2. Estado Atual Verificado (fatos do código)

| Fato | Evidência |
|---|---|
| `agendamento_servicos.valor_unitario REAL NOT NULL DEFAULT 0` **já existe** | `app/migrations/004_atendimento.sql:28` |
| `servicos` **não** tem coluna de valor (apenas `codigo`, `descricao`, `ativo`, `exibir_agendamento`) | `003_servicos.sql`, `017_servicos_exibir_agendamento.sql` |
| `usuarios.papel` existe com CHECK `('administrador','profissional','colaborador')` | `051_multiusuario_whatsapp.sql:42` |
| Dados profissionais residem na tabela `profissional` (`usuario_id UNIQUE`) | `034_profissional.sql` |
| `agendamentos` tem `tipo ('atendimento','compromisso')` e `status` com `'concluido'` | `016_agendamentos_tipo.sql` |
| `agendamentos.usuario_id` é o profissional responsável | `004_atendimento.sql` |
| Pacientes referenciam `pessoas` (`pacientes.pessoa_id`); responsáveis em `paciente_responsaveis` (`principal`) | `002_pessoas.sql` |
| Migrations são registradas **automaticamente** em `schema_migrations` pelo runner — INSERT manual é proibido (causaria `IntegrityError`) | `app/database.py:101-133` |
| Última migration aplicada: `053_log_auditoria.sql` → **próxima livre: 054** | `app/migrations/` |
| Trilha de auditoria disponível: `auditoria.registrar(conn, usuario_id, acao, entidade, entidade_id, antes, depois, origem)`; ações `CREATE/UPDATE/DELETE/SOFT_DELETE` | `app/services/auditoria.py:44` |
| Convenção monetária existente: `REAL` (não centavos inteiros) | `004_atendimento.sql:28` |
| Nenhum código financeiro/operadora/convênio existe — módulo greenfield | `grep` em `app/` |

---

## 3. Modelo de Dados — Migration `054_financeiro.sql`

Três tabelas novas + uma associativa + três ajustes em tabelas existentes.
Convenções do projeto: `TEXT` ISO-8601 para datas (`YYYY-MM-DD` em vencimento/pagamento), `INTEGER 0/1` para booleanos, `criado_em`/`atualizado_em` com `CURRENT_TIMESTAMP`, índices para toda FK (padrão da migration 048), **sem** `INSERT INTO schema_migrations`.

```sql
-- Migration 054: Módulo Financeiro (fluxo de caixa simplificado)
-- Tabelas novas: operadoras, categorias_financeiras, transacoes_financeiras,
--                transacao_agendamentos
-- Ajustes: profissional.percentual_comissao, agendamentos.operadora_id,
--          servicos.valor_unitario

-- ----------------------------------------------------------------------------
-- 1. OPERADORAS DE SAÚDE (lista gerenciável)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS operadoras (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    ativo         INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_operadoras_nome ON operadoras(nome);

-- ----------------------------------------------------------------------------
-- 2. AJUSTES EM TABELAS EXISTENTES
-- ----------------------------------------------------------------------------
-- Percentual de comissão padrão do profissional (D1 — tabela profissional,
-- não usuarios: colaboradores/admins puros não recebem comissão)
ALTER TABLE profissional ADD COLUMN percentual_comissao REAL NOT NULL DEFAULT 0
    CHECK (percentual_comissao >= 0 AND percentual_comissao <= 100);

-- Identificação do convênio no agendamento (NULL = particular)
ALTER TABLE agendamentos ADD COLUMN operadora_id INTEGER REFERENCES operadoras(id);

CREATE INDEX IF NOT EXISTS idx_agendamentos_operadora ON agendamentos(operadora_id);

-- Preço particular sugerido do serviço
ALTER TABLE servicos ADD COLUMN valor_unitario REAL NOT NULL DEFAULT 0
    CHECK (valor_unitario >= 0);

-- ----------------------------------------------------------------------------
-- 3. CATEGORIAS FINANCEIRAS (lista gerenciável)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categorias_financeiras (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    tipo          TEXT    NOT NULL CHECK (tipo IN ('receita', 'despesa', 'ambos')),
    sistema       INTEGER NOT NULL DEFAULT 0 CHECK (sistema IN (0, 1)),
    ativo         INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categorias_fin_nome ON categorias_financeiras(nome);

-- Seeds (sistema=1 → não desativável/renomeável pela UI: usadas por automações)
INSERT OR IGNORE INTO categorias_financeiras (nome, tipo, sistema) VALUES
    ('Atendimentos',     'receita', 1),
    ('Comissões',        'despesa', 1),
    ('Serviços',         'receita', 0),
    ('Outras Receitas',  'receita', 0),
    ('Aluguel',          'despesa', 0),
    ('Condomínio',       'despesa', 0),
    ('Materiais',        'despesa', 0),
    ('Insumos',          'despesa', 0),
    ('Sistemas/Software','despesa', 0),
    ('Impostos/Taxas',   'despesa', 0),
    ('Pró-labore',       'despesa', 0),
    ('Salários',         'despesa', 0),
    ('Outras Despesas',  'despesa', 0);

-- ----------------------------------------------------------------------------
-- 4. TRANSAÇÕES FINANCEIRAS (coração do módulo)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transacoes_financeiras (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo                TEXT    NOT NULL CHECK (tipo IN ('receita', 'despesa')),
    categoria_id        INTEGER NOT NULL,

    -- Vínculos de origem (opcionais)
    operadora_id        INTEGER,          -- receita de lote de convênio
    pessoa_id           INTEGER,          -- pagador (paciente/responsável) ou favorecido
    usuario_id          INTEGER,          -- profissional beneficiário (comissão) ou
                                          -- responsável pela receita particular
    transacao_origem_id INTEGER,          -- receita que gerou esta comissão (estorno)
    criado_por          INTEGER,          -- usuário que registrou o lançamento

    descricao           TEXT    NOT NULL, -- ex.: 'Limpeza', 'Lote Bradesco Julho/2026'
    valor               REAL    NOT NULL CHECK (valor > 0),
    data_vencimento     TEXT    NOT NULL, -- YYYY-MM-DD
    data_pagamento      TEXT,             -- preenchido na baixa

    forma_pagamento     TEXT    CHECK (forma_pagamento IN
                        ('dinheiro','pix','boleto','debito','credito','convenio','outros')),

    -- Parcelamento (todos NULL quando à vista)
    parcela_numero      INTEGER,
    parcela_total       INTEGER,
    grupo_parcela       TEXT,             -- identificador comum às parcelas do mesmo carnê

    status              TEXT    NOT NULL DEFAULT 'pendente'
                        CHECK (status IN ('pendente', 'pago', 'cancelado')),

    criado_em           TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (categoria_id)        REFERENCES categorias_financeiras(id) ON DELETE RESTRICT,
    FOREIGN KEY (operadora_id)        REFERENCES operadoras(id)             ON DELETE RESTRICT,
    FOREIGN KEY (pessoa_id)           REFERENCES pessoas(id)                ON DELETE SET NULL,
    FOREIGN KEY (usuario_id)          REFERENCES usuarios(id)               ON DELETE SET NULL,
    FOREIGN KEY (transacao_origem_id) REFERENCES transacoes_financeiras(id) ON DELETE SET NULL,
    FOREIGN KEY (criado_por)          REFERENCES usuarios(id)               ON DELETE SET NULL,

    CHECK (status != 'pago' OR data_pagamento IS NOT NULL),
    CHECK (
        (parcela_numero IS NULL AND parcela_total IS NULL AND grupo_parcela IS NULL) OR
        (parcela_numero >= 1 AND parcela_total >= 2 AND parcela_numero <= parcela_total
         AND grupo_parcela IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_transacoes_venc_status ON transacoes_financeiras(data_vencimento, status);
CREATE INDEX IF NOT EXISTS idx_transacoes_tipo_status ON transacoes_financeiras(tipo, status);
CREATE INDEX IF NOT EXISTS idx_transacoes_categoria   ON transacoes_financeiras(categoria_id);
CREATE INDEX IF NOT EXISTS idx_transacoes_operadora   ON transacoes_financeiras(operadora_id);
CREATE INDEX IF NOT EXISTS idx_transacoes_pessoa      ON transacoes_financeiras(pessoa_id);
CREATE INDEX IF NOT EXISTS idx_transacoes_usuario     ON transacoes_financeiras(usuario_id);
CREATE INDEX IF NOT EXISTS idx_transacoes_origem      ON transacoes_financeiras(transacao_origem_id);
CREATE INDEX IF NOT EXISTS idx_transacoes_grupo       ON transacoes_financeiras(grupo_parcela);

-- ----------------------------------------------------------------------------
-- 5. VÍNCULO TRANSAÇÃO ↔ AGENDAMENTOS (D2 — N:N)
--    Receita particular: 1 transação → 1 agendamento.
--    Lote de convênio:   1 transação → N agendamentos.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transacao_agendamentos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    transacao_id   INTEGER NOT NULL,
    agendamento_id INTEGER NOT NULL,
    criado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (transacao_id)   REFERENCES transacoes_financeiras(id) ON DELETE CASCADE,
    FOREIGN KEY (agendamento_id) REFERENCES agendamentos(id)           ON DELETE RESTRICT,
    UNIQUE (transacao_id, agendamento_id)
);

CREATE INDEX IF NOT EXISTS idx_trans_agend_agendamento ON transacao_agendamentos(agendamento_id);
```

Invariante de aplicação (não expressável em CHECK, garantida no service): um agendamento não pode estar vinculado a **duas receitas não-canceladas** simultaneamente.

Nota sobre tipo monetário (D7): mantém-se `REAL` por consistência com `agendamento_servicos.valor_unitario`. Todo cálculo aritmético no service usa `round(x, 2)` imediatamente após a operação; comparações usam tolerância de 0,005.

---

## 4. Regras de Negócio

### 4.1 Receita de Atendimento Particular

Disponível na tela de visualização do agendamento/atendimento, para `colaborador` e `administrador`, quando `tipo='atendimento'`, `status='concluido'`, `operadora_id IS NULL` e sem receita ativa vinculada. Botão de ação abre **modal** (padrão canônico do QiON).

Sugestão de valor (nesta ordem):

1. `SUM(quantidade * valor_unitario)` dos `agendamento_servicos` do agendamento, se `> 0` (editável);
2. senão, `SUM(quantidade * servicos.valor_unitario)` dos serviços vinculados, se `> 0` (editável);
3. senão, campo vazio com preenchimento **obrigatório**.

No modal o usuário define: valor, `data_vencimento`, `forma_pagamento`, número de parcelas e `pessoa_id` (default: pessoa do paciente; se paciente tiver responsável `principal` ativo, default é o responsável). Botões **Confirmar** / **Cancelar** na ordem canônica.

**Parcelamento** (`parcelas > 1`): gera N transações com o mesmo `grupo_parcela` (UUID4 hex), `parcela_numero`/`parcela_total`, descrição sufixada `(1/3)`, `(2/3)`…, valor dividido em centavos inteiros, com os centavos que sobram postos um a um nas últimas parcelas (soma das parcelas = valor total; diferença de no máximo R$ 0,01 entre elas), vencimentos mensais a partir da primeira `data_vencimento`. No máximo 24 parcelas (o limite do campo da tela), cada uma de pelo menos R$ 0,01. Todas vinculadas ao agendamento via `transacao_agendamentos`.

### 4.2 Atendimento de Convênio e Lote da Operadora

1. No formulário de agendamento (`tipo='atendimento'`), a recepção seleciona a **Operadora** (opcional; NULL = particular). Com operadora definida, `agendamento_servicos.valor_unitario` fica somente leitura na UI.
2. O atendimento é concluído normalmente, sem exigência de valores.
3. **Montagem do lote** (`/financeiro/lotes/novo`): o gestor filtra por operadora + período de atendimento; o sistema lista agendamentos concluídos daquela operadora **sem receita ativa**, pré-marcados via checkbox. Agendamentos do período podem ser desmarcados; agendamentos elegíveis de outros períodos podem ser incluídos (busca adicional). Ao gravar, cada agendamento é conferido de novo (mesma operadora, atendimento, concluído, sem receita ativa); se um deles mudou, nada é gravado e a tela volta sem ele.
4. O gestor informa o **valor total repassado** pela operadora, `data_vencimento` e confirma → cria **uma** transação de receita (categoria "Atendimentos", `operadora_id` preenchido, `forma_pagamento='convenio'`) + vínculos em `transacao_agendamentos`.
5. A **baixa** ocorre quando o depósito cai em conta (`status='pago'`, `data_pagamento`). Ela é recusada enquanto houver no lote atendimento não concluído (reaberto depois do lote, por exemplo): conclua o atendimento, ou cancele o lote e monte outro.
6. Atendimento com receita ativa (lote ou recebimento particular) pode ser reaberto, mas a operadora dele não muda: trocar, retirar ou pôr operadora é recusado até a receita ser cancelada.

### 4.3 Comissões (automação)

Gatilho: transição de receita para `status='pago'`, quando a receita tem agendamentos vinculados. Executa **na mesma transação SQLite** (`BEGIN IMMEDIATE`) da baixa:

1. Identifica os profissionais (`agendamentos.usuario_id`) dos agendamentos vinculados e seus `profissional.percentual_comissao`.
2. **Base de cálculo por agendamento** (D3): proporcional ao valor dos serviços — `base_i = valor_pago * (valor_servicos_i / Σ valor_servicos)`. Se `Σ valor_servicos = 0` (comum em convênio), rateio igualitário por agendamento. Receita particular (1 agendamento): base = valor pago.
3. `comissao_prof = round(Σ base_i * percentual/100, 2)` por profissional. Percentual `0` → não gera lançamento.
4. Gera **uma despesa por profissional** por evento de baixa: categoria "Comissões", `status='pendente'`, `usuario_id` = profissional, `transacao_origem_id` = receita, `data_vencimento` = data da baixa, descrição `Comissão — {nome} — {descricao da receita}`.
5. Pagamento: painel de comissões agrupa pendências por profissional; "Pagar" dá baixa em todas as comissões pendentes do profissional em um clique.

### 4.4 Baixa, Alteração e Cancelamento

* **Dar baixa**: `status pendente → pago` + `data_pagamento` (default hoje, editável) + `forma_pagamento` se ausente.
* **Estornar baixa** (`pago → pendente`): permitido apenas a `administrador`; se a receita gerou comissões **pendentes**, elas são canceladas junto; se alguma comissão derivada já foi **paga**, o estorno é bloqueado com mensagem orientando ajuste manual (D5).
* **Cancelar** (`→ cancelado`): nunca exclusão física. Receita paga não pode ser cancelada (exige estorno antes). Cancelar receita pendente libera os agendamentos vinculados para novo lançamento. Cancelamento de parcela oferece opção "cancelar parcelas futuras do grupo".
* **Editar**: apenas transações `pendente`. Transações `pago` só via estorno.
* **Cobrança em aberto no Asaas** (item 25.3 do painel "Backlog QiON"): mudar o valor, o vencimento ou o pagador, dar baixa à mão e cancelar são recusados até "Limpar cobrança". Regra completa em `docs/especificacao_integracao_pagamentos_whatsapp.md`, §3.
* Toda mutação registra auditoria: `auditoria.registrar(...)` com entidade `transacao_financeira` (e `operadora`, `categoria_financeira` nos CRUDs), ações `CREATE`/`UPDATE`/`SOFT_DELETE` (cancelamento).

---

## 5. Rotas e UI

Novo grupo **"Financeiro"** na sidebar (após "Gestão"), visível para `administrador` e `colaborador`. Para `profissional`, apenas o item "Minhas Comissões" (D6); o cabeçalho do grupo segue o padrão de ocultação do grupo Cadastros (v1.29.0).

| Rota | Método | Descrição | Acesso |
|---|---|---|---|
| `/financeiro` | GET | Painel financeiro (dashboard do módulo) | admin, colab |
| `/financeiro/transacoes` | GET | Lista gerenciável (filtros: tipo, status, categoria, período, busca) | admin, colab |
| `/financeiro/transacoes/buscar` | GET | Partial HTMX da lista | admin, colab |
| `/financeiro/transacoes/nova` | GET/POST | Lançamento manual (+ Receita / + Despesa) | admin, colab |
| `/financeiro/transacoes/{id}/editar` | GET/POST | Edição (apenas `pendente`) | admin, colab |
| `/financeiro/transacoes/{id}/baixa` | POST | Dar baixa / confirmar recebimento | admin, colab |
| `/financeiro/transacoes/{id}/estorno` | POST | Estornar baixa | admin |
| `/financeiro/transacoes/{id}/cancelar` | POST | Cancelar lançamento | admin, colab |
| `/financeiro/lotes/novo` | GET/POST | Montagem do lote de convênio | admin, colab |
| `/financeiro/comissoes` | GET | Comissões agrupadas por profissional | admin, colab |
| `/financeiro/comissoes/minhas` | GET | Comissões do profissional autenticado | profissional |
| `/financeiro/comissoes/{usuario_id}/pagar` | POST | Quitar comissões pendentes do profissional | admin, colab |
| `/financeiro/operadoras[...]` | CRUD | Lista gerenciável (spec CRUD canônica) | admin, colab |
| `/financeiro/categorias[...]` | CRUD | Lista gerenciável (`sistema=1` protegidas) | admin, colab |

Modal de recebimento particular: integrado à tela existente de detalhe do agendamento (router `atendimento`), via partial HTMX.

### Painel `/financeiro`

Foco na rotina do dia, sem gráficos complexos. Filtro de período: **Hoje / Esta semana / Este mês / Todo período** (default: Este mês).

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│  PAINEL FINANCEIRO      [+ Receita] [+ Despesa]         [ Filtro: Este Mês ▾ ]     │
├───────────────────────────────────────────────────────────────────────────────────┤
│  ┌────────────────┐ ┌────────────────┐ ┌────────────────┐ ┌────────────────┐      │
│  │  A RECEBER     │ │  A PAGAR       │ │ SALDO PREVISTO │ │ MARGEM         │      │
│  │  R$ 14.500,00  │ │  R$ 6.200,00   │ │  R$ 8.300,00   │ │  57%           │      │
│  └────────────────┘ └────────────────┘ └────────────────┘ └────────────────┘      │
├─────────────────────────────────────────┬─────────────────────────────────────────┤
│ CONTAS A RECEBER (HOJE)                 │ CONTAS A PAGAR (HOJE)                   │
│ • Maria Silva — Ortodontia              │ • Dental Cremer — Insumos               │
│   R$ 250,00 (PIX)      [ Confirmar ]    │   R$ 850,00            [ Dar Baixa ]    │
├─────────────────────────────────────────┴─────────────────────────────────────────┤
│ COMISSÕES PENDENTES                                          [ Ver todas → ]      │
│ • Dr. Lucas Santos — 3 lançamentos — Total R$ 840,00           [ Pagar ]          │
└───────────────────────────────────────────────────────────────────────────────────┘
```

* **Cards**: A Receber e A Pagar = pendentes do período; Saldo Previsto = diferença; Margem = `saldo / a_receber` (exibir "—" quando a_receber = 0).
* **Colunas do dia**: vencimentos de hoje + **atrasados** (vencidos e pendentes, destacados), com ação direta.
* **Comissões**: resumo por profissional com quitação em um clique.

Conformidade UI: componentes canônicos (`.btn` + variantes de `components.css`, tokens, sem `style=""` estático, sem JS/CSS inline), busca de pessoa/operadora via busca-por-digitação (ver `docs/design_system.md` § Barra de filtros), valores formatados `R$ 1.234,56` via `QiON.format` (`app/static/js/modules/format.js`). Page JS: `app/static/js/pages/financeiro.js` (+ `financeiro-lote.js` se necessário). Listas seguem `docs/especificacao_crud_lista_gerenciavel.md` (dualidade página/partial, PRG, filtro `normalize()` — regra BR*).

---

## 6. Matriz de Permissões (RBAC) — corrigida

Papéis de `usuarios.papel` (migration 051). Enforcement no router (dependências) **e** no service.

| Operação | Administrador | Profissional | Colaborador |
|---|---|---|---|
| Ver painel financeiro e transações | **Sim** | Não | **Sim** |
| Lançar receitas/despesas (manual e modal) | **Sim** | Não | **Sim** |
| Confirmar recebimento / dar baixa | **Sim** | Não | **Sim** |
| Montar lote de convênio | **Sim** | Não | **Sim** |
| Ver comissões próprias | **Sim** | **Sim** | n/a |
| Ver e pagar comissões de todos | **Sim** | Não | **Sim** ¹ |
| Editar/cancelar lançamento pendente | **Sim** | Não | **Sim** |
| Estornar baixa (pago → pendente) | **Sim** | Não | Não |
| Definir `percentual_comissao` | **Sim** | Não | Não |
| Gerir operadoras e categorias | **Sim** | Não | **Sim** |

¹ Correção sobre a v1: quem paga comissões precisa visualizá-las. A v1 dizia "Visualizar: Não / Pagar: Sim" — inconsistente.

Nota de risco: colaborador com poder de cancelar lançamentos é uma escolha de simplicidade operacional; o mitigador é a trilha de auditoria imutável (v1.30.0) registrando toda mutação com antes/depois.

---

## 7. Decisões de Projeto

| # | Decisão | Recomendação (default) |
|---|---|---|
| D1 | Localização do `percentual_comissao` | Tabela `profissional` (não `usuarios`) — dado profissional; colaboradores não recebem comissão |
| D2 | Vínculo transação ↔ agendamentos | Tabela associativa `transacao_agendamentos`, única para particular (1:1) e lote (1:N) |
| D3 | Rateio de comissão em lote | Proporcional ao valor dos serviços por agendamento; fallback igualitário quando soma = 0 |
| D4 | Parcelamento | Colunas `parcela_numero`/`parcela_total`/`grupo_parcela` na própria tabela (sem tabela extra) |
| D5 | Estorno de receita com comissão derivada | Comissão pendente cancela junto; comissão paga bloqueia o estorno |
| D6 | Visibilidade para `profissional` | Apenas "Minhas Comissões" — sem acesso ao caixa da clínica |
| D7 | Tipo monetário | `REAL` + `round(,2)` — consistente com `agendamento_servicos.valor_unitario` |

---

## 8. Correções sobre a Especificação v1 (registro de revisão)

1. `INSERT INTO schema_migrations` manual removido — o runner (`app/database.py:130`) registra automaticamente; nome do arquivo segue `NNN_nome.sql` → `054_financeiro.sql`.
2. `percentual_comissao` movido de `usuarios` para `profissional` (D1).
3. `transacoes_financeiras.agendamento_id` (1:1) substituído por `transacao_agendamentos` (D2) — o modelo v1 não comportava o Lote de Convênio que a própria v1 descrevia.
4. Categoria **"Comissões"** adicionada aos seeds (a v1 a usava no fluxo C mas não a criava) + flag `sistema` protegendo categorias usadas por automações.
5. Parcelamento ganhou modelagem (`parcela_numero`, `parcela_total`, `grupo_parcela`) e regra de arredondamento.
6. Comissão ganhou `transacao_origem_id` e regras de estorno/cancelamento (D5) — ausentes na v1.
7. Regra de rateio de comissão em lote definida (D3) — a v1 não dizia como dividir o valor do lote entre profissionais.
8. RBAC corrigida (colaborador vê comissões que paga) e completada (estorno, percentual, operadoras/categorias, painel).
9. Adicionados: `criado_por`, integração com trilha de auditoria, índices de FK (padrão 048), CHECKs de coerência (`pago ⇒ data_pagamento`, parcelas), UNIQUE em `operadoras.nome`.
10. Confirmado que `agendamento_servicos.valor_unitario` **já existe** (nenhuma alteração necessária) e que `servicos.valor_unitario` **não existe** (ALTER necessário).
11. Removida a menção a edição de `agendamento_servicos.valor_unitario` no fluxo de convênio como regra de banco — é regra de UI/service (campo somente leitura com operadora definida).
12. Tipografia/typos da v1 corrigidos ("viunculados", "Exempolo", "HOje"); "LUCRO 38%" renomeado para "MARGEM" com fórmula explícita.
