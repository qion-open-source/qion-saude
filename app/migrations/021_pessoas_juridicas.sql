-- Migration 021: Pessoa Jurídica vinculada ao usuário & logomarca

ALTER TABLE pessoas ADD COLUMN logomarca_foto TEXT;

ALTER TABLE documento_modelos ADD COLUMN fonte_cabecalho TEXT NOT NULL DEFAULT 'auto';

CREATE TABLE IF NOT EXISTS pessoas_juridicas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id      INTEGER NOT NULL UNIQUE,
    cnpj            TEXT    NOT NULL UNIQUE,
    nome_fantasia   TEXT    NOT NULL,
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
    pais            TEXT    NOT NULL DEFAULT 'Brasil',
    logomarca_foto  TEXT,
    ativo           INTEGER NOT NULL DEFAULT 1,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT
);
