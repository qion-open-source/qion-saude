-- Migration 073: controle de mensagens não lidas no chat do WhatsApp (W8, item 3.2 do painel WhatsApp).
-- lida_em fica vazio até alguém abrir a conversa no QiON.
-- As mensagens recebidas antes desta versão contam como lidas, para o contador não começar cheio.
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN lida_em TEXT;

UPDATE wapp_mensagens_recebidas SET lida_em = criado_em WHERE lida_em IS NULL;

CREATE INDEX IF NOT EXISTS idx_wapp_recv_nao_lidas ON wapp_mensagens_recebidas(lida_em) WHERE lida_em IS NULL;
