-- Migration 090: liga/desliga da importação de dados guardado no banco (item 24.44). Substitui a variável
-- QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA: o administrador liga e desliga no card "Importação de dados" de
-- /identity/configuracoes, com registro na auditoria. Linha única (id = 1), que começa desligada.

CREATE TABLE IF NOT EXISTS implantacao_config (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    autoatendimento_habilitado  INTEGER NOT NULL DEFAULT 0 CHECK (autoatendimento_habilitado IN (0, 1))
);

INSERT INTO implantacao_config (id)
SELECT 1
WHERE NOT EXISTS (SELECT 1 FROM implantacao_config);
