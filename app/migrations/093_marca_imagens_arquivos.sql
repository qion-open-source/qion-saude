-- Migration 093: nome original de cada imagem da marca aplicada pela tela "Identidade do sistema" (item 18.34).
-- NULL = a imagem vem da instalação. A tela mostra o nome e a situação do cadastro (nome, ícone e logotipo).
-- Instalação que já aplicou imagens pela tela (item 18.33) fica com o nome do arquivo gravado.

ALTER TABLE marca_config ADD COLUMN icone_arquivo TEXT;
ALTER TABLE marca_config ADD COLUMN logo_arquivo TEXT;

UPDATE marca_config SET icone_arquivo = 'icone.png', logo_arquivo = 'logo.png' WHERE imagens_tela = 1;
