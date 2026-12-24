-- Migration 031: Índice parcial em mensagem_fila por agendamento_id — ETR-032 R-04
-- Evita full scan com json_extract em cancelar_mensagens_agendamento.

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_agendamento_id
    ON mensagem_fila (json_extract(template_params, '$.agendamento_id'))
    WHERE status = 'pendente';
