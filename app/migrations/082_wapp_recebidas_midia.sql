-- Migration 082: mídia recebida pelo WhatsApp (item 3.44)
-- A Meta só guarda a mídia por 7 dias; o QiON baixa o arquivo e guarda o caminho junto da mensagem.

ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_id TEXT;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_mime TEXT;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_nome TEXT;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_tamanho INTEGER;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_caminho TEXT;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_situacao TEXT
    CHECK (midia_situacao IN ('pendente', 'baixada', 'falhou', 'expirada'));
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_tentativas INTEGER NOT NULL DEFAULT 0;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_proxima_em TEXT;
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN midia_erro TEXT;
CREATE INDEX IF NOT EXISTS idx_wapp_recv_midia_situacao
    ON wapp_mensagens_recebidas(midia_situacao) WHERE midia_situacao IS NOT NULL;
