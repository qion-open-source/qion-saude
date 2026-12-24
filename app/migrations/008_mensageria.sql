-- Migration 008: Mensageria (Comunicação)
-- Tabelas: mensagem_fila

CREATE TABLE IF NOT EXISTS mensagem_fila (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id      INTEGER,
    corpo          TEXT    NOT NULL,
    anexos         TEXT    DEFAULT '[]',
    agendado_para  TEXT,
    tentativas     INTEGER NOT NULL DEFAULT 0,
    max_tentativas INTEGER NOT NULL DEFAULT 3,
    status         TEXT    NOT NULL DEFAULT 'pendente'
                   CHECK (status IN ('pendente','processando','enviado','falhou','cancelado')),
    erro_mensagem  TEXT,
    enviado_em     TEXT,
    criado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);
