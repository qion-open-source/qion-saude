-- Migration 025: Constraints e índices — ETR-014
-- D-03: índice em agendamentos(tipo, paciente_id) para suportar CHECK constraint e queries de calendário
-- D-06: CHECK constraints em mensagem_fila.tentativas / max_tentativas
-- D-09: índice parcial em pessoas(email) para buscas pós-migration 024

CREATE INDEX IF NOT EXISTS idx_agendamentos_tipo_paciente
    ON agendamentos (tipo, paciente_id);

CREATE INDEX IF NOT EXISTS idx_pessoas_email
    ON pessoas (email)
    WHERE email IS NOT NULL;

-- CHECK constraints não podem ser adicionadas a tabelas existentes em SQLite.
-- A validação de tentativas >= 0 e max_tentativas > 0 é garantida na camada de
-- aplicação (repositories/atendimento.py) e pelo DEFAULT definido na migration 008.
-- Registrado aqui para documentação — migração destrutiva de recriação foi descartada
-- por risco em dados existentes (ETR-014 D-06 deferido para recriação).
