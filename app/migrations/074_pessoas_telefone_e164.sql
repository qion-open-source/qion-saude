-- Migration 074: telefone das pessoas no formato E.164 (+55...), itens 3.9 e 3.11 do painel WhatsApp.
-- O primeiro acesso, o convite, o perfil e a importação gravavam o telefone como digitado, por exemplo
-- "(31) 98429-4661", mas o webhook, o vínculo das mensagens recebidas e o envio comparam com "+55...".
-- Só converte o que tem forma inequívoca de telefone brasileiro (celular com 9 ou fixo), o resto fica como está.
CREATE TEMP TABLE _telefones_074 AS
SELECT id,
       CASE
           WHEN d = '' OR d GLOB '*[^0-9]*' THEN NULL
           WHEN length(d) = 11 AND substr(d, 1, 1) <> '0' AND substr(d, 2, 1) <> '0' AND substr(d, 3, 1) = '9'
               THEN '+55' || d
           WHEN length(d) = 10 AND substr(d, 1, 1) <> '0' AND substr(d, 2, 1) <> '0'
                AND substr(d, 3, 1) IN ('2', '3', '4', '5')
               THEN '+55' || d
           WHEN length(d) = 13 AND substr(d, 1, 2) = '55' AND substr(d, 3, 1) <> '0' AND substr(d, 4, 1) <> '0'
                AND substr(d, 5, 1) = '9'
               THEN '+' || d
           WHEN length(d) = 12 AND substr(d, 1, 2) = '55' AND substr(d, 3, 1) <> '0' AND substr(d, 4, 1) <> '0'
                AND substr(d, 5, 1) IN ('2', '3', '4', '5')
               THEN '+' || d
       END AS novo
FROM (
    SELECT id, replace(replace(replace(replace(replace(trim(telefone), ' ', ''), '(', ''), ')', ''), '-', ''), '.', '') AS d
    FROM pessoas
    WHERE telefone IS NOT NULL AND substr(trim(telefone), 1, 1) <> '+'
);

UPDATE pessoas
SET telefone = (SELECT t.novo FROM _telefones_074 t WHERE t.id = pessoas.id)
WHERE id IN (SELECT id FROM _telefones_074 WHERE novo IS NOT NULL);

DROP TABLE _telefones_074;

-- Mensagens recebidas sem pessoa passam a apontar para quem tem o mesmo número, com ou sem o nono dígito.
UPDATE wapp_mensagens_recebidas
SET pessoa_id = (
    SELECT p.id FROM pessoas p
    WHERE p.telefone = wapp_mensagens_recebidas.de_numero
       OR (
           length(wapp_mensagens_recebidas.de_numero) = 13
           AND substr(wapp_mensagens_recebidas.de_numero, 6, 1) IN ('6', '7', '8', '9')
           AND p.telefone = substr(wapp_mensagens_recebidas.de_numero, 1, 5) || '9'
               || substr(wapp_mensagens_recebidas.de_numero, 6)
       )
    ORDER BY p.id
    LIMIT 1
)
WHERE pessoa_id IS NULL AND de_numero LIKE '+55%';
