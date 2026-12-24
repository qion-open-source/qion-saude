-- Migration 011: WhatsApp — Opt-in / Consentimento (LGPD)
-- Tabelas: wapp_optin

CREATE TABLE IF NOT EXISTS wapp_optin (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id          INTEGER NOT NULL,
    numero_telefone    TEXT    NOT NULL,
    optin              INTEGER NOT NULL DEFAULT 1,
    origem             TEXT    NOT NULL
                       CHECK (origem IN ('manual','webhook','importacao','sistema')),
    data_consentimento TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    data_revogacao     TEXT,
    motivo_revogacao   TEXT,
    ip_origem          TEXT,
    criado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_wapp_optin_pessoa_numero
    ON wapp_optin(pessoa_id, numero_telefone);
CREATE INDEX IF NOT EXISTS idx_wapp_optin_pessoa  ON wapp_optin(pessoa_id);
CREATE INDEX IF NOT EXISTS idx_wapp_optin_numero  ON wapp_optin(numero_telefone);
