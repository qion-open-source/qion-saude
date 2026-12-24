-- Migration 027: Remove UNIQUE de prontuarios.agendamento_id
-- Permite múltiplos prontuários por agendamento (1-para-N).
-- SQLite não suporta DROP CONSTRAINT, portanto recria a tabela.

PRAGMA foreign_keys = OFF;

CREATE TABLE prontuarios_new (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    agendamento_id   INTEGER NOT NULL,
    paciente_id      INTEGER NOT NULL,
    usuario_id       INTEGER NOT NULL,
    conteudo         TEXT    NOT NULL,
    data_atendimento TEXT    NOT NULL,
    hora_inicio      TEXT,
    hora_fim         TEXT,
    assinado         INTEGER NOT NULL DEFAULT 0,
    assinado_em      TEXT,
    assinado_por     INTEGER,
    hash_assinatura  TEXT,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (agendamento_id) REFERENCES agendamentos(id) ON DELETE CASCADE,
    FOREIGN KEY (paciente_id)    REFERENCES pacientes(id)    ON DELETE RESTRICT,
    FOREIGN KEY (usuario_id)     REFERENCES usuarios(id)     ON DELETE RESTRICT,
    FOREIGN KEY (assinado_por)   REFERENCES usuarios(id)     ON DELETE SET NULL
);

INSERT INTO prontuarios_new SELECT * FROM prontuarios;

DROP TABLE prontuarios;
ALTER TABLE prontuarios_new RENAME TO prontuarios;

CREATE INDEX IF NOT EXISTS idx_prontuarios_agendamento ON prontuarios (agendamento_id);
CREATE INDEX IF NOT EXISTS idx_prontuarios_paciente    ON prontuarios (paciente_id);

PRAGMA foreign_keys = ON;
