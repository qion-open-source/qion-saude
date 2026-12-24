-- Migration 075: nome do perfil do WhatsApp de quem escreve (item 3.18 do painel WhatsApp).
-- A Meta manda contacts[].profile.name junto com cada mensagem recebida. É o nome que a pessoa escolheu no
-- WhatsApp: serve só de sugestão ao salvar o contato. As mensagens recebidas antes desta versão ficam sem nome.
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN perfil_nome TEXT;
