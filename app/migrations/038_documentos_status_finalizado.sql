-- Migration 038: Renomeia status 'assinado' (finalização interna) → 'finalizado'
-- e adiciona status 'assinado' com novo sentido (ICP-Brasil).
-- Modelo: rascunho → finalizado → assinado(ICP) → cancelado
-- SQLite não suporta ALTER COLUMN CHECK → recria a tabela (padrão da migration 027).
--
-- D3: colunas assinado/assinado_em/assinado_por/hash_assinatura mantidas como
-- campos da finalização interna (status 'finalizado' mapeia para essas colunas).

PRAGMA foreign_keys = OFF;

CREATE TABLE documentos_new (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id             INTEGER NOT NULL,
    pessoa_id              INTEGER NOT NULL,
    numero_documento       TEXT,
    titulo                 TEXT    NOT NULL,
    tipos_compativeis      TEXT    NOT NULL,
    conteudo               TEXT    NOT NULL,
    conteudo_texto_simples TEXT,
    assinado               INTEGER NOT NULL DEFAULT 0,
    assinado_em            TEXT,
    hash_assinatura        TEXT,
    status                 TEXT    NOT NULL DEFAULT 'rascunho'
                           CHECK (status IN ('rascunho','finalizado','assinado','cancelado')),
    data_hora_emissao      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    criado_em              TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    assinado_por           INTEGER,
    FOREIGN KEY (usuario_id)   REFERENCES usuarios(id) ON DELETE RESTRICT,
    FOREIGN KEY (pessoa_id)    REFERENCES pessoas(id)  ON DELETE RESTRICT,
    FOREIGN KEY (assinado_por) REFERENCES usuarios(id) ON DELETE SET NULL
);

-- Migração de dados:
--   status='assinado' + artefato ICP presente → mantém 'assinado' (novo sentido: ICP-Brasil)
--   status='assinado' + sem artefato ICP      → 'finalizado' (finalização interna)
--   rascunho / cancelado                      → inalterados
INSERT INTO documentos_new (
    id, usuario_id, pessoa_id, numero_documento, titulo, tipos_compativeis,
    conteudo, conteudo_texto_simples, assinado, assinado_em, hash_assinatura,
    status, data_hora_emissao, criado_em, atualizado_em, assinado_por
)
SELECT
    id, usuario_id, pessoa_id, numero_documento, titulo, tipos_compativeis,
    conteudo, conteudo_texto_simples, assinado, assinado_em, hash_assinatura,
    CASE
        WHEN status = 'assinado' AND EXISTS (
            SELECT 1 FROM documentos_arquivos
            WHERE documento_id = documentos.id AND tipo = 'assinado_icp'
        ) THEN 'assinado'
        WHEN status = 'assinado' THEN 'finalizado'
        ELSE status
    END,
    data_hora_emissao, criado_em, atualizado_em, assinado_por
FROM documentos;

DROP TABLE documentos;
ALTER TABLE documentos_new RENAME TO documentos;

CREATE INDEX IF NOT EXISTS idx_documentos_usuario
    ON documentos (usuario_id);
CREATE INDEX IF NOT EXISTS idx_documentos_pessoa
    ON documentos (pessoa_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_documentos_numero
    ON documentos (numero_documento)
    WHERE numero_documento IS NOT NULL;

PRAGMA foreign_keys = ON;
