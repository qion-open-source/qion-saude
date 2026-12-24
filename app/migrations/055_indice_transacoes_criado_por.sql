-- Migration 055: índice de cobertura para transacoes_financeiras.criado_por
-- Paridade com as demais 6 FKs de transacoes_financeiras (migration 054), que já
-- têm índice próprio (categoria_id, operadora_id, pessoa_id, usuario_id,
-- transacao_origem_id, grupo_parcela). criado_por (FK para usuarios) havia ficado
-- sem cobertura.

CREATE INDEX IF NOT EXISTS idx_transacoes_criado_por ON transacoes_financeiras(criado_por);
