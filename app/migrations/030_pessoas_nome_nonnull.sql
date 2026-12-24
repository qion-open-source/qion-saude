-- Migration 030: pessoas.nome_completo NOT NULL — ETR-032 D-01
-- NULLs existentes recebem placeholder 'NOME NÃO INFORMADO' para satisfazer a constraint.

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE pessoas_v3 (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cpf             TEXT,
    nome_completo   TEXT    NOT NULL,
    data_nascimento TEXT,
    sexo            TEXT    CHECK (sexo IN ('M', 'F', 'X')),
    email           TEXT,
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
    logomarca_foto  TEXT,
    ativo           INTEGER NOT NULL DEFAULT 1,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(cpf)
);

INSERT INTO pessoas_v3
    SELECT id, cpf,
           COALESCE(NULLIF(TRIM(nome_completo), ''), 'NOME NÃO INFORMADO'),
           data_nascimento, sexo, email, telefone,
           cep, logradouro, numero, complemento,
           bairro, cidade, estado, pais, idioma, logomarca_foto,
           ativo, criado_em, atualizado_em
    FROM pessoas;

DROP TABLE pessoas;
ALTER TABLE pessoas_v3 RENAME TO pessoas;

CREATE INDEX IF NOT EXISTS idx_pessoas_email
    ON pessoas (email)
    WHERE email IS NOT NULL;

PRAGMA foreign_key_check('pessoas');

COMMIT;
PRAGMA foreign_keys = ON;
