-- Migration 065: 10a finalidade de mensageria -- 'envio_cobranca' (Fase 1 MVP
-- SumUp, cobranca via WhatsApp com botao CTA URL dinamico).
--
-- Amplia o CHECK de `finalidade` em wapp_templates E em mensagem_fila. Como
-- ambas ja tinham a coluna com CHECK fechado (058), ampliar exige recriar as
-- tabelas -- SQLite nao faz ALTER ... CHECK (mesmo padrao das migrations 051 e
-- 058). Colunas/tipos/defaults identicos aos ja confirmados em
-- 051_multiusuario_whatsapp.sql (mensagem_fila) e 058_finalidades_mensageria.sql
-- (wapp_templates + coluna finalidade de mensagem_fila) -- nada inventado nem
-- omitido, so o CHECK de finalidade ganha 'envio_cobranca'.

PRAGMA foreign_keys = OFF;
BEGIN;

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. wapp_templates -- CHECK de finalidade ampliado (9 -> 10)
-- ─────────────────────────────────────────────────────────────────────────────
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
                         'recuperar_senha',
                         'envio_cobranca'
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

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. mensagem_fila -- mesmo CHECK ampliado na coluna finalidade (recriacao
--    completa: a coluna ja existia com CHECK fechado desde a 058)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE mensagem_fila_new (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id      INTEGER NOT NULL,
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
    finalidade      TEXT
                    CHECK (finalidade IN (
                        'confirmacao_agendamento',
                        'lembrete_consulta',
                        'envio_documento',
                        'envio_documento_aceite',
                        'mensagem_resposta',
                        'mensagem_livre',
                        'enviar_nova_senha',
                        'enviar_convite',
                        'recuperar_senha',
                        'envio_cobranca'
                    )),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT,
    FOREIGN KEY (pessoa_id)  REFERENCES pessoas(id)  ON DELETE RESTRICT
);

INSERT INTO mensagem_fila_new
    (id, usuario_id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, cancelado_em, criado_em, wamid,
     tipo, template_nome, template_params, numero_destino, doc_arquivo_id, finalidade)
SELECT
     id, usuario_id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, cancelado_em, criado_em, wamid,
     tipo, template_nome, template_params, numero_destino, doc_arquivo_id, finalidade
FROM mensagem_fila;

DROP TABLE mensagem_fila;
ALTER TABLE mensagem_fila_new RENAME TO mensagem_fila;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mensagem_fila_wamid
    ON mensagem_fila(wamid) WHERE wamid IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_agendado_para ON mensagem_fila(agendado_para);
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_usuario       ON mensagem_fila(usuario_id, status);

PRAGMA foreign_key_check('mensagem_fila');

COMMIT;
PRAGMA foreign_keys = ON;
