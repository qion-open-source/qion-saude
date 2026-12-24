-- Migration 010: WhatsApp — Templates HSM
-- Tabelas: wapp_templates

CREATE TABLE IF NOT EXISTS wapp_templates (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    template_id_meta TEXT    NOT NULL UNIQUE,
    nome             TEXT    NOT NULL,
    idioma           TEXT    NOT NULL DEFAULT 'pt_BR',
    categoria        TEXT    NOT NULL
                     CHECK (categoria IN ('AUTHENTICATION','MARKETING','UTILITY')),
    status           TEXT    NOT NULL
                     CHECK (status IN (
                         'APPROVED','PENDING','REJECTED','PAUSED','DISABLED'
                     )),
    componentes      TEXT    NOT NULL DEFAULT '[]',
    sincronizado_em  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wapp_tpl_nome   ON wapp_templates(nome);
CREATE INDEX IF NOT EXISTS idx_wapp_tpl_status ON wapp_templates(status);
