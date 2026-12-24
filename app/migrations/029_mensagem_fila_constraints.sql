-- Migration 029: mensagem_fila — CHECK constraints e coluna cancelado_em
-- D-04: CHECK (tentativas >= 0) e CHECK (max_tentativas > 0)
-- R-09: coluna cancelado_em TEXT para rastreio de quando a mensagem foi cancelada

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE mensagem_fila_new (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id       INTEGER,
    corpo           TEXT    NOT NULL,
    anexos          TEXT    DEFAULT '[]',
    agendado_para   TEXT,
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
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);

INSERT INTO mensagem_fila_new
    (id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, criado_em, wamid, tipo, template_nome,
     template_params, numero_destino)
SELECT  id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
        status, erro_mensagem, enviado_em, criado_em, wamid, tipo, template_nome,
        template_params, numero_destino
FROM mensagem_fila;

DROP TABLE mensagem_fila;
ALTER TABLE mensagem_fila_new RENAME TO mensagem_fila;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mensagem_fila_wamid
    ON mensagem_fila(wamid) WHERE wamid IS NOT NULL;

PRAGMA foreign_key_check('mensagem_fila');

COMMIT;
PRAGMA foreign_keys = ON;
