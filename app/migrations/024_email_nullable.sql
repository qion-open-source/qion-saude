-- Migration 024: Torna email opcional na tabela pessoas
-- email agora é nullable — string vazia era aceita mas é semanticamente inválida
-- Após migration 021, pessoas já tem logomarca_foto.
PRAGMA foreign_keys = OFF;

CREATE TABLE pessoas_v2 (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cpf             TEXT,
    nome_completo   TEXT,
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

INSERT INTO pessoas_v2
    SELECT id, cpf, nome_completo, data_nascimento, sexo,
           NULLIF(TRIM(COALESCE(email, '')), ''),
           telefone, cep, logradouro, numero, complemento,
           bairro, cidade, estado, pais, idioma, logomarca_foto,
           ativo, criado_em, atualizado_em
    FROM pessoas;

DROP TABLE pessoas;
ALTER TABLE pessoas_v2 RENAME TO pessoas;

-- Boas práticas: após recriação destrutiva de tabela com PRAGMA foreign_keys = OFF,
-- executar PRAGMA foreign_key_check('pessoas') para detectar violações de FK
-- antes de reabilitar. Omitido nesta migration histórica, aplicado a partir de 026.
PRAGMA foreign_keys = ON;
