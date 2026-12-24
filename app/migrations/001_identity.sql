-- Migration 001: Identidade do Usuário do Sistema
-- Tabelas: usuarios, usuario_horarios

CREATE TABLE IF NOT EXISTS usuarios (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id     INTEGER NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    senha_hash    TEXT    NOT NULL,
    ativo         INTEGER NOT NULL DEFAULT 1,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS usuario_horarios (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id               INTEGER NOT NULL,
    dia_semana               INTEGER NOT NULL CHECK (dia_semana BETWEEN 1 AND 7),
    hora_inicio              TEXT    NOT NULL,
    hora_fim                 TEXT    NOT NULL,
    duracao_padrao_minutos   INTEGER NOT NULL DEFAULT 30,
    ativo                    INTEGER NOT NULL DEFAULT 1,
    criado_em                TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em            TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
    CHECK (hora_inicio < hora_fim),
    CHECK (duracao_padrao_minutos > 0 AND duracao_padrao_minutos <= 240)
);
