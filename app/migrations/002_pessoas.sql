-- Migration 002: Pessoas
-- Tabelas: pessoas, pacientes, paciente_responsaveis

CREATE TABLE IF NOT EXISTS pessoas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cpf             TEXT    NOT NULL,
    nome_completo   TEXT,
    data_nascimento TEXT,
    sexo            TEXT    CHECK (sexo IN ('M', 'F', 'X')),
    email           TEXT    NOT NULL,
    telefone        TEXT,
    cep             TEXT,
    logradouro      TEXT,
    numero          TEXT,
    complemento     TEXT,
    bairro          TEXT,
    cidade          TEXT,
    estado          TEXT    CHECK (estado IS NULL OR estado IN (
                        'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA',
                        'MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN',
                        'RS','RO','RR','SC','SP','SE','TO'
                    )),
    pais            TEXT    DEFAULT 'Brasil',
    idioma          TEXT    DEFAULT 'pt-BR',
    ativo           INTEGER NOT NULL DEFAULT 1,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(cpf)
);

CREATE TABLE IF NOT EXISTS pacientes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id     INTEGER NOT NULL UNIQUE,
    observacoes   TEXT,
    ativo         INTEGER NOT NULL DEFAULT 1,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS paciente_responsaveis (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    paciente_id      INTEGER NOT NULL,
    pessoa_id        INTEGER NOT NULL,
    grau_proximidade TEXT    NOT NULL CHECK (grau_proximidade IN ('pai','mae','avo','tutor','outros')),
    principal        INTEGER NOT NULL DEFAULT 1,
    ativo            INTEGER NOT NULL DEFAULT 1,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paciente_id) REFERENCES pacientes(id) ON DELETE CASCADE,
    FOREIGN KEY (pessoa_id)   REFERENCES pessoas(id)   ON DELETE RESTRICT,
    UNIQUE(paciente_id, pessoa_id)
);
