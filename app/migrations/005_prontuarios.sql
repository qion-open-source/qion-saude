-- Migration 005: Registro do Atendimento (Prontuários)
-- Tabelas: prontuario_modelos, prontuarios, prontuario_anexos

CREATE TABLE IF NOT EXISTS prontuario_modelos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo        TEXT    NOT NULL,
    descricao     TEXT,
    conteudo      TEXT    NOT NULL,
    ativo         INTEGER NOT NULL DEFAULT 1,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS prontuarios (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    agendamento_id   INTEGER NOT NULL UNIQUE,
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

CREATE TABLE IF NOT EXISTS prontuario_anexos (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    prontuario_id            INTEGER NOT NULL,
    criado_por               INTEGER,
    nome_arquivo_original    TEXT    NOT NULL,
    nome_arquivo_armazenado  TEXT    NOT NULL,
    caminho_arquivo          TEXT    NOT NULL,
    mime_type                TEXT    NOT NULL,
    tamanho_bytes            INTEGER NOT NULL,
    criado_em                TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (prontuario_id) REFERENCES prontuarios(id) ON DELETE CASCADE,
    FOREIGN KEY (criado_por)    REFERENCES usuarios(id)    ON DELETE SET NULL
);
