-- Migration 023: Índices faltantes para performance e integridade referencial
-- ETR-003-02: agendamentos.paciente_id (verificar_conflito_paciente faz full scan sem este índice)
-- ETR-003-03: mensagem_fila(status, agendado_para) (dispatcher consulta por status/agendado_para)

CREATE INDEX IF NOT EXISTS idx_agendamentos_paciente
    ON agendamentos (paciente_id);

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_status_agendado
    ON mensagem_fila (status, agendado_para);
