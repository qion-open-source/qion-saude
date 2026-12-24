-- Migration 041: mensagem_fila — adiciona doc_arquivo_id para envio de documentos via WhatsApp
-- Coluna nullable. Registros existentes ficam com NULL.
-- Modelo: 029_mensagem_fila_constraints.sql e 040_mensagem_fila_agendado_para_not_null.sql
-- (ambas incluem PRAGMA foreign_key_check antes de reativar PRAGMA foreign_keys)

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE mensagem_fila_new (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id       INTEGER,
    corpo           TEXT    NOT NULL,
    anexos          TEXT    DEFAULT '[]',
    agendado_para   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tentativas      INTEGER NOT NULL DEFAULT 0     CHECK (tentativas >= 0),
    max_tentativas  INTEGER NOT NULL DEFAULT 3     CHECK (max_tentativas > 0),
    status          TEXT    NOT NULL DEFAULT 'pendente'
                    CHECK (status IN ('pendente','processando','enviado','falhou','cancelado')),
    erro_mensagem   TEXT,
    enviado_em      TEXT,
    cancelado_em    TEXT,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    wamid           TEXT,
    tipo            TEXT    NOT NULL DEFAULT 'texto'
                    CHECK (tipo IN ('texto','template','midia')),
    template_nome   TEXT,
    template_params TEXT    NOT NULL DEFAULT '{}',
    numero_destino  TEXT,
    doc_arquivo_id  INTEGER REFERENCES documentos_arquivos(id) ON DELETE SET NULL,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);

INSERT INTO mensagem_fila_new
    (id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, cancelado_em, criado_em, wamid,
     tipo, template_nome, template_params, numero_destino)
SELECT
     id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, cancelado_em, criado_em, wamid,
     tipo, template_nome, template_params, numero_destino
FROM mensagem_fila;

DROP TABLE mensagem_fila;
ALTER TABLE mensagem_fila_new RENAME TO mensagem_fila;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mensagem_fila_wamid
    ON mensagem_fila(wamid) WHERE wamid IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_agendado_para
    ON mensagem_fila(agendado_para);

PRAGMA foreign_key_check('mensagem_fila');

COMMIT;
PRAGMA foreign_keys = ON;
