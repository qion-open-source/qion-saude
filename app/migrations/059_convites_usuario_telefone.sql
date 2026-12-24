-- Migration 059: convites_usuario ganha telefone (opcional), permitindo o
-- envio do convite via WhatsApp (finalidade `enviar_convite`, já suportada
-- desde a migration 058) diretamente da tela de Convites.
ALTER TABLE convites_usuario ADD COLUMN telefone TEXT NULL;
