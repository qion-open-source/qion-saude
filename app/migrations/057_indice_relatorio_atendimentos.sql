-- Migration 057: índice para relatório de atendimentos concluídos (Fase 1 — auditoria de queries)
-- Beneficia atendimento.py: contar_relatorio/listar_relatorio_paginado
-- (WHERE status='concluido' AND tipo='atendimento' AND date(data_hora_inicio) BETWEEN ...
--  ORDER BY data_hora_inicio DESC). Antes: SCAN agendamentos + TEMP B-TREE FOR ORDER BY
-- comprovado com EXPLAIN QUERY PLAN sobre ~5k linhas sintéticas. Depois: SEARCH via índice,
-- ORDER BY satisfeito sem sort adicional (auditoria das consultas do SQLite).
CREATE INDEX IF NOT EXISTS idx_agendamentos_status_tipo_data
    ON agendamentos(status, tipo, data_hora_inicio);
