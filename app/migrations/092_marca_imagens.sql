-- Migration 092: imagens da marca escolhidas pelo administrador no card "Identidade do sistema" de
-- /identity/configuracoes (item 18.33), com registro na auditoria. imagens_tela = 1: valem os arquivos de
-- uploads_perfil/marca_sistema/ativa/ (pasta de dados); 0: os de QUION_MARCA_DIR ou os padrão do QiON.
-- imagens_versao sobe a cada Aplicar e a cada Restaurar padrão e entra no ?v= dos endereços das imagens.

ALTER TABLE marca_config ADD COLUMN imagens_tela INTEGER NOT NULL DEFAULT 0 CHECK (imagens_tela IN (0, 1));
ALTER TABLE marca_config ADD COLUMN imagens_versao INTEGER NOT NULL DEFAULT 0;
