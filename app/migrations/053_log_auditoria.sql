-- Migration 053: Trilha de auditoria de ações de usuário
-- Tabela: log_auditoria (append-only, imutável)

CREATE TABLE IF NOT EXISTS log_auditoria (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id   INTEGER,
    acao         TEXT NOT NULL CHECK (acao IN ('CREATE','UPDATE','DELETE','SOFT_DELETE')),
    entidade     TEXT NOT NULL,
    entidade_id  INTEGER NOT NULL,
    dados_antes  TEXT,
    dados_depois TEXT,
    origem       TEXT NOT NULL DEFAULT 'ui' CHECK (origem IN ('ui','importacao','webhook','sistema')),
    criado_em    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_log_auditoria_entidade ON log_auditoria(entidade, entidade_id);
CREATE INDEX IF NOT EXISTS idx_log_auditoria_usuario  ON log_auditoria(usuario_id);
CREATE INDEX IF NOT EXISTS idx_log_auditoria_criado   ON log_auditoria(criado_em);

CREATE TRIGGER IF NOT EXISTS trg_log_auditoria_no_update
BEFORE UPDATE ON log_auditoria
BEGIN
    SELECT RAISE(ABORT, 'log_auditoria é imutável');
END;

CREATE TRIGGER IF NOT EXISTS trg_log_auditoria_no_delete
BEFORE DELETE ON log_auditoria
BEGIN
    SELECT RAISE(ABORT, 'log_auditoria é imutável');
END;
