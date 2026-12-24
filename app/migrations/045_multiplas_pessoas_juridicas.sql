-- Migration 045: Suporte a múltiplas pessoas jurídicas por usuário
--
-- 1. Recria pessoas_juridicas sem UNIQUE em usuario_id
-- 2. Adiciona usuarios.pj_ativa_id (PJ atualmente vinculada)
-- 3. Backfill pj_ativa_id a partir das PJs existentes
-- 4. Atualiza caminhos de logomarca no banco (arquivo físico mantém nome antigo)

PRAGMA foreign_keys = OFF;

-- Passo 1: recriação sem UNIQUE em usuario_id
DROP TABLE IF EXISTS pessoas_juridicas_nova;
CREATE TABLE pessoas_juridicas_nova (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id      INTEGER NOT NULL,
    cnpj            TEXT    NOT NULL UNIQUE,
    nome_fantasia   TEXT    NOT NULL,
    email           TEXT,
    telefone        TEXT,
    cep             TEXT,
    logradouro      TEXT,
    numero          TEXT,
    complemento     TEXT,
    bairro          TEXT,
    cidade          TEXT,
    estado          TEXT    CHECK (estado IS NULL OR estado IN (
                        'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA',
                        'MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN',
                        'RS','RO','RR','SC','SP','SE','TO'
                    )),
    pais            TEXT    NOT NULL DEFAULT 'Brasil',
    logomarca_foto  TEXT,
    ativo           INTEGER NOT NULL DEFAULT 1,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT
);

INSERT INTO pessoas_juridicas_nova
    SELECT id, usuario_id, cnpj, nome_fantasia, email, telefone,
           cep, logradouro, numero, complemento, bairro, cidade,
           estado, pais, logomarca_foto, ativo, criado_em, atualizado_em
    FROM pessoas_juridicas;

DROP TABLE pessoas_juridicas;
ALTER TABLE pessoas_juridicas_nova RENAME TO pessoas_juridicas;

-- Passo 2: índice simples (era UNIQUE)
DROP INDEX IF EXISTS idx_pessoas_juridicas_usuario;
CREATE INDEX IF NOT EXISTS idx_pessoas_juridicas_usuario
    ON pessoas_juridicas(usuario_id);

-- Passo 3: coluna pj_ativa_id em usuarios
ALTER TABLE usuarios ADD COLUMN pj_ativa_id INTEGER
    REFERENCES pessoas_juridicas(id);

-- Passo 4: backfill — marca a PJ existente como ativa para cada usuário
UPDATE usuarios
SET pj_ativa_id = (
    SELECT id FROM pessoas_juridicas
    WHERE usuario_id = usuarios.id AND ativo = 1
    LIMIT 1
);

-- Passo 5: atualiza caminho da logomarca no banco
-- Arquivo físico mantém o nome antigo. PJs com logomarca verão imagem quebrada
-- até o próximo re-upload (exibir dica nas interfaces).
UPDATE pessoas_juridicas
SET logomarca_foto = CASE
    WHEN logomarca_foto IS NOT NULL
    THEN 'uploads/logomarcas/pj_' || CAST(id AS TEXT) ||
         substr(logomarca_foto, instr(logomarca_foto, '.'))
    ELSE NULL
END;

PRAGMA foreign_key_check('pessoas_juridicas');
PRAGMA foreign_key_check('usuarios');

PRAGMA foreign_keys = ON;
