-- Migration 013: Mensagem Fila — Campos WhatsApp
-- Adiciona rastreamento de wamid, tipo de mensagem e suporte a templates HSM

ALTER TABLE mensagem_fila ADD COLUMN wamid           TEXT;
ALTER TABLE mensagem_fila ADD COLUMN tipo            TEXT NOT NULL DEFAULT 'texto'
    CHECK (tipo IN ('texto','template','midia'));
ALTER TABLE mensagem_fila ADD COLUMN template_nome   TEXT;
ALTER TABLE mensagem_fila ADD COLUMN template_params TEXT NOT NULL DEFAULT '{}';
ALTER TABLE mensagem_fila ADD COLUMN numero_destino  TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mensagem_fila_wamid
    ON mensagem_fila(wamid) WHERE wamid IS NOT NULL;
