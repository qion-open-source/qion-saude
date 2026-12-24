-- Migration 064: log de eventos de webhook de pagamento recebidos
-- (Fase 1 MVP SumUp). Observabilidade/depuracao -- NAO e trava de
-- deduplicacao: o payload da SumUp nao expoe um evento_id real (so repete o
-- id do checkout a cada notificacao); a idempotencia de verdade vem de
-- dar_baixa() rejeitar transacao que nao esta 'pendente' (guarda FIN-01).
-- Tabela nova, sem FK -- o checkout_id pode chegar antes de haver transacao
-- correspondente neste QiON. payload_cifrado usa o mesmo Fernet de
-- app/services/pagamentos/crypto.py.

CREATE TABLE IF NOT EXISTS pagamento_webhook_eventos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    gateway_nome    TEXT    NOT NULL,
    checkout_id     TEXT    NOT NULL,
    payload_cifrado TEXT    NOT NULL,
    processado_em   TEXT,
    erro            TEXT,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pagamento_webhook_eventos_checkout
    ON pagamento_webhook_eventos(gateway_nome, checkout_id);
