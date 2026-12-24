-- Migration 076: mensagens enviadas sem pessoa passam a apontar para quem tem o mesmo número (item 3.22 do
-- painel WhatsApp). A resposta dentro da janela de 24 h vai sem pessoa; ao cadastrar o número depois, só as
-- recebidas eram ligadas, e a enviada ficava sozinha numa conversa "Não cadastrado". Com e sem o nono dígito,
-- como na 074. As que ainda estão na fila (pendente ou processando) ficam como estão: com pessoa, o despachante
-- passaria a exigir consentimento.
UPDATE mensagem_fila
SET pessoa_id = (
    SELECT p.id FROM pessoas p
    WHERE p.telefone = mensagem_fila.numero_destino
       OR (
           length(mensagem_fila.numero_destino) = 13
           AND substr(mensagem_fila.numero_destino, 6, 1) IN ('6', '7', '8', '9')
           AND p.telefone = substr(mensagem_fila.numero_destino, 1, 5) || '9' || substr(mensagem_fila.numero_destino, 6)
       )
    ORDER BY p.id
    LIMIT 1
)
WHERE pessoa_id IS NULL
  AND status NOT IN ('pendente', 'processando')
  AND numero_destino LIKE '+55%';
