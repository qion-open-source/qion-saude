-- Migration 086: cobranças de gateway que o lançamento já teve e foram limpas (item 1.32). O link continua válido no
-- gateway; o webhook procura aqui o checkout que já não é o do lançamento. resultado: baixa_aplicada ou conferir.
CREATE TABLE cobrancas_anteriores (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    transacao_id         INTEGER NOT NULL REFERENCES transacoes_financeiras(id),
    gateway_nome         TEXT    NOT NULL,
    gateway_cobranca_id  TEXT    NOT NULL,
    limpa_por            INTEGER REFERENCES usuarios(id),
    limpa_em             TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    gateway_status_bruto TEXT,
    pago_em              TEXT,
    resultado            TEXT    CHECK (resultado IN ('baixa_aplicada', 'conferir')),
    UNIQUE (gateway_nome, gateway_cobranca_id)
);

CREATE INDEX idx_cobrancas_anteriores_transacao ON cobrancas_anteriores(transacao_id);
