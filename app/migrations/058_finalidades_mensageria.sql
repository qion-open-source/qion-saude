-- Migration 058: amplia o catálogo de finalidades de mensageria (3 -> 9),
-- adiciona rastreio de finalidade por mensagem da fila e registro de aceite
-- de documento via WhatsApp (base de não repúdio).
-- Contexto: docs/especificacao_mensageria_tipos_mensagem.md (D1, D2, E2).
-- Modelo de recriação de tabela: 042_wapp_templates_finalidade.sql.

PRAGMA foreign_keys = OFF;
BEGIN;

-- 1. wapp_templates — CHECK de finalidade ampliado para as 9 finalidades canônicas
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
                         'envio_documento',
                         'envio_documento_aceite',
                         'mensagem_resposta',
                         'mensagem_livre',
                         'enviar_nova_senha',
                         'enviar_convite',
                         'recuperar_senha'
                     )),
    sincronizado_em  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    wapp_waba_id     TEXT
);

INSERT INTO wapp_templates_new
    (id, template_id_meta, nome, idioma, categoria, status,
     componentes, finalidade, sincronizado_em, criado_em, wapp_waba_id)
SELECT
     id, template_id_meta, nome, idioma, categoria, status,
     componentes, finalidade, sincronizado_em, criado_em, wapp_waba_id
FROM wapp_templates;

DROP TABLE wapp_templates;
ALTER TABLE wapp_templates_new RENAME TO wapp_templates;

CREATE INDEX IF NOT EXISTS idx_wapp_tpl_nome   ON wapp_templates(nome);
CREATE INDEX IF NOT EXISTS idx_wapp_tpl_status ON wapp_templates(status);
CREATE INDEX IF NOT EXISTS idx_wapp_tpl_waba   ON wapp_templates(wapp_waba_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_wapp_tpl_finalidade
    ON wapp_templates(finalidade) WHERE finalidade IS NOT NULL;

PRAGMA foreign_key_check('wapp_templates');

-- 2. mensagem_fila — rastreio da finalidade de negócio de cada mensagem enviada
-- (mesmo CHECK de wapp_templates.finalidade; NULL para linhas históricas). Coluna
-- nova sem NOT NULL/DEFAULT não exige recriação de tabela em SQLite.
ALTER TABLE mensagem_fila ADD COLUMN finalidade TEXT
    CHECK (finalidade IN (
        'confirmacao_agendamento',
        'lembrete_consulta',
        'envio_documento',
        'envio_documento_aceite',
        'mensagem_resposta',
        'mensagem_livre',
        'enviar_nova_senha',
        'enviar_convite',
        'recuperar_senha'
    ));

-- 3. documento_aceites — registro append-only de aceite de documento via botão
-- do WhatsApp (base de não repúdio). Idempotência por (documento_id, wamid)
-- garantida por índice único.
CREATE TABLE IF NOT EXISTS documento_aceites (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id     INTEGER NOT NULL,
    mensagem_fila_id INTEGER NOT NULL,
    wamid            TEXT    NOT NULL,
    numero           TEXT    NOT NULL,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (documento_id)     REFERENCES documentos(id)    ON DELETE CASCADE,
    FOREIGN KEY (mensagem_fila_id) REFERENCES mensagem_fila(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_documento_aceites_documento ON documento_aceites(documento_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_documento_aceites_doc_wamid
    ON documento_aceites(documento_id, wamid);

COMMIT;
PRAGMA foreign_keys = ON;
