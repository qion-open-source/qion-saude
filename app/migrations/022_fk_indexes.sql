-- Migration 022: Índices para Foreign Keys sem cobertura
-- Otimiza JOINs e verificações de integridade referencial em DELETEs/UPDATEs

CREATE INDEX IF NOT EXISTS idx_usuarios_pessoa
    ON usuarios(pessoa_id);

CREATE INDEX IF NOT EXISTS idx_pacientes_pessoa
    ON pacientes(pessoa_id);

CREATE INDEX IF NOT EXISTS idx_paciente_responsaveis_paciente
    ON paciente_responsaveis(paciente_id);

CREATE INDEX IF NOT EXISTS idx_paciente_responsaveis_pessoa
    ON paciente_responsaveis(pessoa_id);

CREATE INDEX IF NOT EXISTS idx_prontuarios_agendamento
    ON prontuarios(agendamento_id);

CREATE INDEX IF NOT EXISTS idx_prontuarios_usuario
    ON prontuarios(usuario_id);

CREATE INDEX IF NOT EXISTS idx_prontuarios_paciente
    ON prontuarios(paciente_id);

CREATE INDEX IF NOT EXISTS idx_prontuarios_assinado_por
    ON prontuarios(assinado_por);

CREATE INDEX IF NOT EXISTS idx_documentos_usuario
    ON documentos(usuario_id);

CREATE INDEX IF NOT EXISTS idx_documentos_pessoa
    ON documentos(pessoa_id);

CREATE INDEX IF NOT EXISTS idx_documento_modelos_criado_por
    ON documento_modelos(criado_por);

CREATE INDEX IF NOT EXISTS idx_calendario_criado_por
    ON calendario(criado_por);

CREATE INDEX IF NOT EXISTS idx_agendamento_servicos_servico
    ON agendamento_servicos(servico_id);

CREATE INDEX IF NOT EXISTS idx_agendamento_anexos_criado_por
    ON agendamento_anexos(criado_por);

CREATE INDEX IF NOT EXISTS idx_prontuario_anexos_criado_por
    ON prontuario_anexos(criado_por);

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_pessoa
    ON mensagem_fila(pessoa_id);

CREATE INDEX IF NOT EXISTS idx_pessoas_juridicas_usuario
    ON pessoas_juridicas(usuario_id);
