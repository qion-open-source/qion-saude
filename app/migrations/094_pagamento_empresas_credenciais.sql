-- Migration 094: empresas de pagamento e credenciais por titular (troca SumUp -> Asaas, item 22.4).
-- A credencial nasce inativa; o indice parcial deixa no maximo uma PF e uma PJ ativas por usuario.
-- A credencial PJ aponta para uma pessoa juridica (o servico do P2 confere que e do administrador, D20);
-- a PF nao aponta para nenhuma. A URL do webhook usa webhook_id_publico, gerado pelo sistema, nunca o id.
-- usuario_pagamento_config (SumUp) segue em uso ate o P4 (item 22.7).

CREATE TABLE IF NOT EXISTS pagamento_empresas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    cnpj          TEXT,
    provedor      TEXT    NOT NULL CHECK (provedor IN ('asaas')),
    site          TEXT,
    observacoes   TEXT,
    ativo         INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pagamento_credenciais (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    empresa_id            INTEGER NOT NULL REFERENCES pagamento_empresas(id) ON DELETE RESTRICT,
    usuario_id            INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    titular_tipo          TEXT    NOT NULL CHECK (titular_tipo IN ('pf', 'pj')),
    pessoa_juridica_id    INTEGER REFERENCES pessoas_juridicas(id) ON DELETE RESTRICT,
    api_key_cifrada       TEXT    NOT NULL,
    webhook_token_cifrado TEXT,
    webhook_id_publico    TEXT    NOT NULL UNIQUE,
    gateway_webhook_id    TEXT,
    ambiente              TEXT    NOT NULL DEFAULT 'producao' CHECK (ambiente IN ('sandbox', 'producao')),
    ativo                 INTEGER NOT NULL DEFAULT 0 CHECK (ativo IN (0, 1)),
    criado_em             TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((titular_tipo = 'pj' AND pessoa_juridica_id IS NOT NULL)
        OR (titular_tipo = 'pf' AND pessoa_juridica_id IS NULL))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pagamento_credenciais_ativa
    ON pagamento_credenciais(usuario_id, titular_tipo) WHERE ativo = 1;
CREATE INDEX IF NOT EXISTS idx_pagamento_credenciais_empresa ON pagamento_credenciais(empresa_id);
CREATE INDEX IF NOT EXISTS idx_pagamento_credenciais_pj ON pagamento_credenciais(pessoa_juridica_id);
