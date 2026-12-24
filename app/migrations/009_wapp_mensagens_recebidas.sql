-- Migration 009: WhatsApp — Mensagens Recebidas
-- Tabelas: wapp_mensagens_recebidas

CREATE TABLE IF NOT EXISTS wapp_mensagens_recebidas (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    wamid            TEXT    NOT NULL UNIQUE,
    de_numero        TEXT    NOT NULL,
    pessoa_id        INTEGER,
    tipo_mensagem    TEXT    NOT NULL
                     CHECK (tipo_mensagem IN (
                         'text','image','audio','video','document',
                         'location','contacts','interactive','button',
                         'order','system','unknown'
                     )),
    conteudo         TEXT,
    payload_raw      TEXT    NOT NULL,
    timestamp_wapp   TEXT    NOT NULL,
    processado       INTEGER NOT NULL DEFAULT 0,
    erro             TEXT,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_wapp_recv_wamid     ON wapp_mensagens_recebidas(wamid);
CREATE INDEX IF NOT EXISTS idx_wapp_recv_de_numero ON wapp_mensagens_recebidas(de_numero);
CREATE INDEX IF NOT EXISTS idx_wapp_recv_pessoa    ON wapp_mensagens_recebidas(pessoa_id);
