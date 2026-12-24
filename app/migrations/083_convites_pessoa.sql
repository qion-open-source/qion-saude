-- Migration 083: convites_usuario ganha pessoa_id (opcional): o convite liga o acesso a um cadastro que já existe,
-- escolhido por quem convida (item 3.3). Sem ela, o aceite continua criando pessoa nova.

ALTER TABLE convites_usuario ADD COLUMN pessoa_id INTEGER REFERENCES pessoas(id) ON DELETE SET NULL;
