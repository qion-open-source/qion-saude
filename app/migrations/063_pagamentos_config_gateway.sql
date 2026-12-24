-- Migration 063: credenciais do gateway de pagamento por usuario
-- (Fase 1 MVP SumUp). Mesmo padrao de usuario_whatsapp_config (migration 051):
-- uma linha por usuario, credenciais cifradas em repouso (Fernet, via
-- app/services/pagamentos/crypto.py), nunca em .env.
--
-- Regra de aplicacao (nao expressavel em CHECK entre tabelas no SQLite, igual a
-- usuario_whatsapp_config): a service layer so grava/le a configuracao do
-- usuario com papel='administrador' vigente (decisao D9).

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE IF NOT EXISTS usuario_pagamento_config (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id              INTEGER NOT NULL,
    gateway_nome            TEXT    NOT NULL CHECK (gateway_nome IN ('sumup')),
    api_key_cifrada         TEXT    NOT NULL,
    webhook_segredo_cifrado TEXT,
    ambiente                TEXT    NOT NULL DEFAULT 'producao' CHECK (ambiente IN ('sandbox','producao')),
    ativo                   INTEGER NOT NULL DEFAULT 1,
    criado_em               TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em           TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
    UNIQUE (usuario_id, gateway_nome)
);

CREATE INDEX IF NOT EXISTS idx_usuario_pagamento_config_usuario ON usuario_pagamento_config(usuario_id);

PRAGMA foreign_key_check('usuario_pagamento_config');

COMMIT;
PRAGMA foreign_keys = ON;
