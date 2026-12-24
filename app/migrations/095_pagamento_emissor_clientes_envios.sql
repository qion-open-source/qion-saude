-- Migration 095: emissor da cobranca no lancamento, cliente de cada pessoa por credencial, eventos do
-- webhook por credencial e resultado do envio por canal (troca SumUp -> Asaas, item 22.4).
-- pessoa_gateway_clientes guarda o id do cliente na conta do emissor (so vale naquela conta); na mesclagem de
-- cadastros a linha do cadastro que sai e apagada e o P2 acha o cliente de novo pelo CPF.
-- pagamento_webhook_eventos ganha credencial_id e evento_id: o Asaas entrega "pelo menos uma vez" e o indice
-- parcial recusa o evento repetido da mesma credencial; as linhas antigas (SumUp) ficam com os dois NULL.

ALTER TABLE transacoes_financeiras ADD COLUMN pagamento_credencial_id INTEGER REFERENCES pagamento_credenciais(id);
ALTER TABLE transacoes_financeiras ADD COLUMN emissor_tipo TEXT CHECK (emissor_tipo IS NULL OR emissor_tipo IN ('pf', 'pj'));

CREATE INDEX IF NOT EXISTS idx_transacoes_pagamento_credencial ON transacoes_financeiras(pagamento_credencial_id);

CREATE TABLE IF NOT EXISTS pessoa_gateway_clientes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_id     INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    credencial_id INTEGER NOT NULL REFERENCES pagamento_credenciais(id) ON DELETE CASCADE,
    cliente_id    TEXT    NOT NULL,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (pessoa_id, credencial_id)
);

CREATE INDEX IF NOT EXISTS idx_pessoa_gateway_clientes_credencial ON pessoa_gateway_clientes(credencial_id);

ALTER TABLE pagamento_webhook_eventos ADD COLUMN credencial_id INTEGER REFERENCES pagamento_credenciais(id);
ALTER TABLE pagamento_webhook_eventos ADD COLUMN evento_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_pagamento_webhook_eventos_evento
    ON pagamento_webhook_eventos(credencial_id, evento_id) WHERE evento_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS cobranca_envios (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    transacao_id INTEGER NOT NULL REFERENCES transacoes_financeiras(id) ON DELETE CASCADE,
    canal        TEXT    NOT NULL CHECK (canal IN ('whatsapp', 'email')),
    status       TEXT    NOT NULL CHECK (status IN ('enviado', 'enfileirado', 'indisponivel', 'falhou')),
    detalhe      TEXT,
    mensagem_ref TEXT,
    criado_em    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_cobranca_envios_transacao ON cobranca_envios(transacao_id);
