-- Migration 097: envio por BSUID e pedido do número na conversa sem número (item 3.28 do painel WhatsApp).
-- mensagem_fila.bsuid_destino: BSUID de quem recebe; o envio vai por "recipient" quando não há número, e o
-- recipient_user_id dos avisos de entrega fica gravado aqui. mensagem_fila.pede_numero: 1 na mensagem interativa
-- request_contact_info (botão da Meta para a pessoa compartilhar o número).
-- wapp_mensagens_recebidas.numero_compartilhado: número que a pessoa compartilhou por esse botão.
-- documento_aceites.bsuid: BSUID de quem aceitou o documento (o número pode não vir).
ALTER TABLE mensagem_fila ADD COLUMN bsuid_destino TEXT;
ALTER TABLE mensagem_fila ADD COLUMN pede_numero INTEGER NOT NULL DEFAULT 0 CHECK (pede_numero IN (0, 1));
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_bsuid_destino ON mensagem_fila(bsuid_destino);
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN numero_compartilhado TEXT;
ALTER TABLE documento_aceites ADD COLUMN bsuid TEXT;
