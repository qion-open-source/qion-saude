-- Migration 006: Documentos Clínicos
-- Tabelas: documento_modelos, documentos

CREATE TABLE IF NOT EXISTS documento_modelos (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_por         INTEGER,
    titulo             TEXT    NOT NULL,
    descricao          TEXT,
    tipos_compativeis  TEXT    NOT NULL,
    conteudo           TEXT    NOT NULL,
    ativo              INTEGER NOT NULL DEFAULT 1,
    criado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (criado_por) REFERENCES usuarios(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS documentos (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id           INTEGER NOT NULL,
    pessoa_id            INTEGER NOT NULL,
    numero_documento     TEXT,
    titulo               TEXT    NOT NULL,
    tipos_compativeis    TEXT    NOT NULL,
    conteudo             TEXT    NOT NULL,
    conteudo_texto_simples TEXT,
    assinado             INTEGER NOT NULL DEFAULT 0,
    assinado_em          TEXT,
    hash_assinatura      TEXT,
    status               TEXT    NOT NULL DEFAULT 'rascunho'
                         CHECK (status IN ('rascunho','assinado','cancelado')),
    data_hora_emissao    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    criado_em            TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT,
    FOREIGN KEY (pessoa_id)  REFERENCES pessoas(id)  ON DELETE RESTRICT
);
