-- Migration 061: Anexos diretos do paciente (upload sem depender de agendamento)
-- Tabela nova: paciente_anexos. Nenhuma alteração em tabelas existentes.

CREATE TABLE IF NOT EXISTS paciente_anexos (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    paciente_id              INTEGER NOT NULL,
    data_aquisicao           TEXT    NOT NULL,
    nome_arquivo_original    TEXT    NOT NULL,
    nome_arquivo_armazenado  TEXT    NOT NULL,
    caminho_arquivo          TEXT    NOT NULL,
    mime_type                TEXT    NOT NULL,
    tamanho_bytes            INTEGER NOT NULL,
    caminho_preview          TEXT,
    criado_por               INTEGER,
    criado_em                TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em            TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paciente_id) REFERENCES pacientes(id) ON DELETE CASCADE,
    FOREIGN KEY (criado_por)  REFERENCES usuarios(id)  ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_paciente_anexos_paciente    ON paciente_anexos(paciente_id);
CREATE INDEX IF NOT EXISTS idx_paciente_anexos_data_acq    ON paciente_anexos(data_aquisicao);
CREATE INDEX IF NOT EXISTS idx_paciente_anexos_criado_por  ON paciente_anexos(criado_por);
