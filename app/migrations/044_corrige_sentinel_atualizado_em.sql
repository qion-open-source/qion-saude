-- C-D-001: substitui o sentinel '1970-01-01 00:00:00' por criado_em
-- em agendamento_servicos, que recebeu atualizado_em via ALTER TABLE ADD COLUMN NOT NULL
-- na migration 032_audit_columns.sql. SQLite não aceitou DEFAULT CURRENT_TIMESTAMP
-- nesse contexto, portanto todos os registros (pré-existentes e novos) ficaram com
-- a data-sentinela — criado_em é a melhor aproximação disponível.
--
-- Nota: mensagem_fila.atualizado_em foi eliminada na migration 040 ao recriar
-- a tabela — não há sentinela a corrigir nela.

UPDATE agendamento_servicos
   SET atualizado_em = criado_em
 WHERE atualizado_em = '1970-01-01 00:00:00';
