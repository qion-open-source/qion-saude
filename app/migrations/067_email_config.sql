-- Migration 067: credenciais do gateway de e-mail (Brevo) por usuario. Canal
-- complementar de recuperacao de senha, desacoplado do nucleo OTP: a Meta
-- reclassificou os templates enviar_nova_senha/recuperar_senha como
-- AUTHENTICATION e nega submissao por elegibilidade de conta WABA -- o e-mail
-- (usuarios.email, sempre presente) serve como fallback garantido. Mesmo
-- padrao de usuario_pagamento_config (migration 063): uma linha por usuario,
-- credenciais cifradas em repouso (Fernet, chave propria via
-- app/services/email/crypto.py, nunca reaproveitando QUION_PAGAMENTOS_FERNET_KEY
-- nem QUION_WAPP_FERNET_KEY).
--
-- Regra de aplicacao (nao expressavel em CHECK entre tabelas no SQLite, igual a
-- usuario_pagamento_config): a service layer so grava/le a configuracao do
-- usuario com papel='administrador' vigente.

PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE IF NOT EXISTS usuario_email_config (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id        INTEGER NOT NULL,
    provedor          TEXT    NOT NULL CHECK (provedor IN ('brevo')),
    api_key_cifrada   TEXT    NOT NULL,
    remetente_email   TEXT    NOT NULL,
    remetente_nome    TEXT,
    ativo             INTEGER NOT NULL DEFAULT 1,
    criado_em         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
    UNIQUE (usuario_id, provedor)
);

CREATE INDEX IF NOT EXISTS idx_usuario_email_config_usuario ON usuario_email_config(usuario_id);

PRAGMA foreign_key_check('usuario_email_config');

COMMIT;
PRAGMA foreign_keys = ON;
