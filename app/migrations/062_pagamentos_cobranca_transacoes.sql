-- Migration 062: colunas de cobranca via gateway de pagamento em
-- transacoes_financeiras (Fase 1 MVP SumUp).
--
-- Nenhuma recriacao de tabela: colunas TEXT nulas por padrao, sem CHECK novo
-- (SQLite aceita ADD COLUMN direto nesse caso). O status de negocio continua
-- exclusivamente em transacoes_financeiras.status; gateway_status_bruto e so o
-- valor cru do gateway, para auditoria/depuracao, nunca lido por logica de
-- negocio.

ALTER TABLE transacoes_financeiras ADD COLUMN gateway_nome TEXT;
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_cobranca_id TEXT;       -- SumUp: checkout.id
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_link_pagamento TEXT;    -- SumUp: checkout.hosted_checkout_url
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_link_token TEXT;        -- token opaco p/ redirecionamento do botao (D7) -- nunca o id sequencial
ALTER TABLE transacoes_financeiras ADD COLUMN gateway_status_bruto TEXT;      -- PENDING/PAID/FAILED/EXPIRED -- so auditoria/depuracao, NUNCA lido por logica de negocio

CREATE UNIQUE INDEX IF NOT EXISTS uq_transacoes_gateway_cobranca
    ON transacoes_financeiras(gateway_nome, gateway_cobranca_id)
    WHERE gateway_cobranca_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_transacoes_gateway_link_token
    ON transacoes_financeiras(gateway_link_token)
    WHERE gateway_link_token IS NOT NULL;
