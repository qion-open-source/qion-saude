-- Migration 066: codigo de verificacao efemero para redefinicao de senha via
-- WhatsApp. A Meta reclassificou o template `enviar_nova_senha` de UTILITY para
-- AUTHENTICATION -- corpo fixo de 1 variavel ("Seu codigo de verificacao e
-- {{1}}...") + botao "Copiar codigo". O fluxo passa a enviar um codigo de 6
-- digitos (nunca a senha real); a senha so muda depois que o usuario prova
-- posse do codigo. O codigo nunca e gravado em texto puro -- so o hash bcrypt.
-- Padrao de tabela espelhado de convites_usuario (051): token unico, expiracao,
-- uso unico, contador de tentativas.

CREATE TABLE IF NOT EXISTS codigos_verificacao_whatsapp (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id  INTEGER NOT NULL,
    finalidade  TEXT    NOT NULL
                CHECK (finalidade IN ('enviar_nova_senha','recuperar_senha')),
    token       TEXT    NOT NULL UNIQUE,
    codigo_hash TEXT    NOT NULL,
    tentativas  INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
    expira_em   TEXT    NOT NULL,
    usado_em    TEXT,
    criado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_codigos_verif_wapp_token
    ON codigos_verificacao_whatsapp(token);
CREATE INDEX IF NOT EXISTS idx_codigos_verif_wapp_usuario
    ON codigos_verificacao_whatsapp(usuario_id);
