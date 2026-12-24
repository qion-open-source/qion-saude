-- Migration 016: tipo de agendamento (atendimento/compromisso)
-- Recria tabela agendamentos: tipo, paciente_id nullable, desmarcado no CHECK

PRAGMA foreign_keys = OFF;

CREATE TABLE agendamentos_new (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id         INTEGER NOT NULL,
    paciente_id        INTEGER,
    tipo               TEXT    NOT NULL DEFAULT 'atendimento'
                       CHECK (tipo IN ('atendimento', 'compromisso')),
    data_hora_inicio   TEXT    NOT NULL,
    data_hora_fim      TEXT    NOT NULL,
    observacoes        TEXT,
    status             TEXT    NOT NULL DEFAULT 'agendado'
                       CHECK (status IN (
                           'agendado','confirmado','em_espera','em_atendimento',
                           'concluido','faltou','remarcado','desmarcado','cancelado'
                       )),
    criado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id)  REFERENCES usuarios(id)  ON DELETE RESTRICT,
    FOREIGN KEY (paciente_id) REFERENCES pacientes(id) ON DELETE RESTRICT,
    CHECK (data_hora_inicio < data_hora_fim),
    CHECK (
        (tipo = 'atendimento' AND paciente_id IS NOT NULL) OR
        (tipo = 'compromisso' AND paciente_id IS NULL)
    )
);

INSERT INTO agendamentos_new
    (id, usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim,
     observacoes, status, criado_em, atualizado_em)
SELECT
    id, usuario_id, paciente_id, 'atendimento', data_hora_inicio, data_hora_fim,
    observacoes, status, criado_em, atualizado_em
FROM agendamentos;

DROP TABLE agendamentos;
ALTER TABLE agendamentos_new RENAME TO agendamentos;

CREATE INDEX IF NOT EXISTS idx_agendamentos_usuario_inicio_status
    ON agendamentos (usuario_id, data_hora_inicio, status);

-- Boas práticas: após recriação destrutiva de tabela com PRAGMA foreign_keys = OFF,
-- executar PRAGMA foreign_key_check('agendamentos') para detectar violações de FK
-- antes de reabilitar. Omitido nesta migration histórica, aplicado a partir de 026.
PRAGMA foreign_keys = ON;
