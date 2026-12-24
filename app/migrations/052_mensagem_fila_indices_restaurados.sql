-- Migration 052: Restaura índices de mensagem_fila perdidos em recriações de tabela
--
-- idx_mensagem_fila_status_agendado (023) e idx_mensagem_fila_agendamento_id (031) não
-- foram recriados pelas migrations 040, 041 e 051, todas DROP+CREATE completas de
-- mensagem_fila. Sem eles, o polling do dispatcher WhatsApp (a cada 30s) e o
-- cancelamento de mensagens por agendamento fazem full table scan.

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_status_agendado
    ON mensagem_fila (status, agendado_para);

CREATE INDEX IF NOT EXISTS idx_mensagem_fila_agendamento_id
    ON mensagem_fila (json_extract(template_params, '$.agendamento_id'))
    WHERE status = 'pendente';
