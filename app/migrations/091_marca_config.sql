-- Migration 091: nome do sistema escolhido pelo administrador no card "Identidade do sistema" de
-- /identity/configuracoes (item 18.16), com registro na auditoria. Linha única (id = 1); nome NULL = vale o
-- QUION_MARCA_NOME do .env ou, sem ele, o padrão QiON (app/marca.py).

CREATE TABLE IF NOT EXISTS marca_config (
    id    INTEGER PRIMARY KEY CHECK (id = 1),
    nome  TEXT
);

INSERT INTO marca_config (id)
SELECT 1
WHERE NOT EXISTS (SELECT 1 FROM marca_config);
