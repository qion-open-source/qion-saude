-- Migration 042: wapp_templates — coluna finalidade para papel do template
-- Permite que o usuário designe qual template serve a cada papel automático.
-- Modelo: migration 027_prontuarios_multi.sql

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE wapp_templates_new (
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
    finalidade       TEXT
                     CHECK (finalidade IN (
                         'confirmacao_agendamento',
                         'lembrete_consulta',
                         'envio_documento'
                     )),
    sincronizado_em  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO wapp_templates_new
    (id, template_id_meta, nome, idioma, categoria, status,
     componentes, finalidade, sincronizado_em, criado_em)
SELECT
     id, template_id_meta, nome, idioma, categoria, status,
     componentes, NULL, sincronizado_em, criado_em
FROM wapp_templates;

DROP TABLE wapp_templates;
ALTER TABLE wapp_templates_new RENAME TO wapp_templates;

CREATE INDEX IF NOT EXISTS idx_wapp_tpl_nome   ON wapp_templates(nome);
CREATE INDEX IF NOT EXISTS idx_wapp_tpl_status ON wapp_templates(status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_wapp_tpl_finalidade
    ON wapp_templates(finalidade) WHERE finalidade IS NOT NULL;

PRAGMA foreign_key_check('wapp_templates');

COMMIT;
PRAGMA foreign_keys = ON;
