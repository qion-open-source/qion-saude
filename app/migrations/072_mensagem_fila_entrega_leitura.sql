-- Migration 072: entrega e leitura de cada mensagem enviada pelo WhatsApp (W7, item 3.1 do painel WhatsApp).
-- A Meta avisa pelo webhook quando a mensagem foi entregue e quando foi lida.
-- O status da fila continua com os 5 valores atuais: entrega e leitura ficam em colunas próprias.
ALTER TABLE mensagem_fila ADD COLUMN entregue_em TEXT;
ALTER TABLE mensagem_fila ADD COLUMN lido_em TEXT;
