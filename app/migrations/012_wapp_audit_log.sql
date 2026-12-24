-- Migration 012: WhatsApp — Log de Auditoria
-- Tabelas: wapp_audit_log

CREATE TABLE IF NOT EXISTS wapp_audit_log (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    acao               TEXT    NOT NULL,
    pessoa_id          INTEGER,
    mensagem_fila_id   INTEGER,
    wamid              TEXT,
    http_status        INTEGER,
    detalhe            TEXT    NOT NULL DEFAULT '{}',
    criado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id)        REFERENCES pessoas(id)       ON DELETE SET NULL,
    FOREIGN KEY (mensagem_fila_id) REFERENCES mensagem_fila(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_wapp_audit_acao   ON wapp_audit_log(acao);
CREATE INDEX IF NOT EXISTS idx_wapp_audit_pessoa ON wapp_audit_log(pessoa_id);
CREATE INDEX IF NOT EXISTS idx_wapp_audit_wamid  ON wapp_audit_log(wamid);
CREATE INDEX IF NOT EXISTS idx_wapp_audit_criado ON wapp_audit_log(criado_em);
