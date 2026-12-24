-- Migration 071: número de quem escreve no WhatsApp gravado com "+" (W10, item 3.4 do painel WhatsApp).
-- A Meta manda o número sem "+", e mensagem_fila e pessoas.telefone usam "+". Sem o "+", a resposta a um
-- número não cadastrado abria uma segunda conversa no chat (chave n:<numero> diferente).
UPDATE wapp_mensagens_recebidas
SET de_numero = '+' || de_numero
WHERE de_numero <> '' AND substr(de_numero, 1, 1) <> '+';

-- Mensagens antigas sem pessoa passam a apontar para quem já está cadastrado com o mesmo número.
UPDATE wapp_mensagens_recebidas
SET pessoa_id = (
    SELECT p.id FROM pessoas p WHERE p.telefone = wapp_mensagens_recebidas.de_numero ORDER BY p.id LIMIT 1
)
WHERE pessoa_id IS NULL
  AND EXISTS (SELECT 1 FROM pessoas p WHERE p.telefone = wapp_mensagens_recebidas.de_numero);
