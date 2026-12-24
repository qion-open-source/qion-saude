-- Migration 056: Módulo de POPs (catálogo de modelos para impressão sob demanda)
-- Tabelas novas: pop_categorias, pop_modelos. Nenhuma alteração em tabelas existentes.

CREATE TABLE IF NOT EXISTS pop_categorias (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    descricao     TEXT,
    ativo         INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_pop_categorias_nome ON pop_categorias(nome);

CREATE TABLE IF NOT EXISTS pop_modelos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    categoria_id    INTEGER NOT NULL,
    codigo_pop      TEXT    NOT NULL,              -- Ex.: POP-BIO-001
    titulo          TEXT    NOT NULL,
    orgao_regulador TEXT,                          -- D1: texto livre
    conteudo        TEXT    NOT NULL,              -- HTML (Quill) com tags {{variavel}}
    versao          TEXT    NOT NULL DEFAULT '1.0',
    fonte_cabecalho TEXT    NOT NULL DEFAULT 'auto'
                    CHECK (fonte_cabecalho IN ('auto', 'pf', 'pj')),
    ativo           INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_por      INTEGER,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (categoria_id) REFERENCES pop_categorias(id) ON DELETE RESTRICT,
    FOREIGN KEY (criado_por)   REFERENCES usuarios(id)       ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_pop_modelos_codigo      ON pop_modelos(codigo_pop);
CREATE INDEX        IF NOT EXISTS idx_pop_modelos_categoria   ON pop_modelos(categoria_id);
CREATE INDEX        IF NOT EXISTS idx_pop_modelos_criado_por  ON pop_modelos(criado_por);

INSERT INTO pop_categorias (nome, descricao) VALUES
    ('Biossegurança',                 'Práticas de biossegurança e EPIs'),
    ('Limpeza e Desinfecção',         'Higienização de ambientes, superfícies e instrumentais'),
    ('Gestão de Resíduos (PGRSS)',    'Plano de Gerenciamento de Resíduos de Serviços de Saúde'),
    ('Atendimento Clínico',           'Rotinas assistenciais e de atendimento'),
    ('Emergências',                   'Condutas de emergência, incl. parada cardiorrespiratória'),
    ('Armazenamento de Medicamentos', 'Conservação de medicamentos, vacinas e termolábeis');
