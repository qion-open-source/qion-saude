-- Migration 018: Torna CPF opcional na tabela pessoas
-- CPF agora é nullable — múltiplos NULL são permitidos pelo UNIQUE do SQLite
PRAGMA foreign_keys = OFF;

CREATE TABLE pessoas_new (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cpf             TEXT,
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

INSERT INTO pessoas_new
    SELECT id, NULLIF(TRIM(cpf), ''), nome_completo, data_nascimento, sexo,
           email, telefone, cep, logradouro, numero, complemento,
           bairro, cidade, estado, pais, idioma, ativo, criado_em, atualizado_em
    FROM pessoas;

DROP TABLE pessoas;
ALTER TABLE pessoas_new RENAME TO pessoas;

-- Boas práticas: após recriação destrutiva de tabela com PRAGMA foreign_keys = OFF,
-- executar PRAGMA foreign_key_check('pessoas') para detectar violações de FK
-- antes de reabilitar. Omitido nesta migration histórica, aplicado a partir de 026.
PRAGMA foreign_keys = ON;
