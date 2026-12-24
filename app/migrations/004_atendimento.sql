-- Migration 004: Atendimento
-- Tabelas: agendamentos, agendamento_servicos, agendamento_anexos

CREATE TABLE IF NOT EXISTS agendamentos (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id         INTEGER NOT NULL,
    paciente_id        INTEGER NOT NULL,
    data_hora_inicio   TEXT    NOT NULL,
    data_hora_fim      TEXT    NOT NULL,
    observacoes        TEXT,
    status             TEXT    NOT NULL DEFAULT 'agendado'
                       CHECK (status IN (
                           'agendado','confirmado','em_espera','em_atendimento',
                           'concluido','faltou','remarcado','cancelado'
                       )),
    criado_em          TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id)  REFERENCES usuarios(id)  ON DELETE RESTRICT,
    FOREIGN KEY (paciente_id) REFERENCES pacientes(id) ON DELETE RESTRICT,
    CHECK (data_hora_inicio < data_hora_fim)
);

CREATE TABLE IF NOT EXISTS agendamento_servicos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    agendamento_id INTEGER NOT NULL,
    servico_id     INTEGER NOT NULL,
    quantidade     INTEGER NOT NULL DEFAULT 1,
    valor_unitario REAL    NOT NULL DEFAULT 0,
    criado_em      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (agendamento_id) REFERENCES agendamentos(id) ON DELETE CASCADE,
    FOREIGN KEY (servico_id)     REFERENCES servicos(id)     ON DELETE RESTRICT,
    CHECK (quantidade > 0),
    CHECK (valor_unitario >= 0)
);

CREATE TABLE IF NOT EXISTS agendamento_anexos (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    agendamento_id           INTEGER NOT NULL,
    criado_por               INTEGER,
    nome_arquivo_original    TEXT    NOT NULL,
    nome_arquivo_armazenado  TEXT    NOT NULL,
    caminho_arquivo          TEXT    NOT NULL,
    mime_type                TEXT    NOT NULL,
    tamanho_bytes            INTEGER NOT NULL,
    criado_em                TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (agendamento_id) REFERENCES agendamentos(id) ON DELETE CASCADE,
    FOREIGN KEY (criado_por)     REFERENCES usuarios(id)     ON DELETE SET NULL
);
