-- Migration 060: documentos ganha codigo_verificacao_qr, código dedicado e
-- curto (independente do hash_assinatura) usado como _secretCode no
-- protocolo de QR Code do VALIDAR/ITI.
ALTER TABLE documentos ADD COLUMN codigo_verificacao_qr TEXT;
