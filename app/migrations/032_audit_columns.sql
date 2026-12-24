-- D-04: coluna de auditoria ausente em agendamento_servicos (tabela com estado mutável)
-- SQLite não aceita DEFAULT CURRENT_TIMESTAMP em ALTER TABLE ADD COLUMN NOT NULL;
-- registros pré-existentes recebem sentinela '1970-01-01 00:00:00'.
ALTER TABLE agendamento_servicos
    ADD COLUMN atualizado_em TEXT NOT NULL DEFAULT '1970-01-01 00:00:00';

-- D-05: coluna de auditoria ausente em mensagem_fila (tabela com estado mutável)
ALTER TABLE mensagem_fila
    ADD COLUMN atualizado_em TEXT NOT NULL DEFAULT '1970-01-01 00:00:00';
