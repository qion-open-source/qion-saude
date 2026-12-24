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
