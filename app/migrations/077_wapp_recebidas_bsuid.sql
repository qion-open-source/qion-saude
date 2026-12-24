-- Migration 077: BSUID de quem escreve (item 3.25 do painel WhatsApp).
-- Quem usa nome de usuário no WhatsApp pode chegar sem o número; a Meta manda então só o BSUID
-- (messages[].from_user_id, contacts[].user_id). O webhook grava o BSUID sempre, também quando o número vem.
-- As mensagens recebidas antes desta versão ficam sem BSUID.
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN bsuid TEXT;
CREATE INDEX IF NOT EXISTS idx_wapp_recv_bsuid ON wapp_mensagens_recebidas(bsuid);
