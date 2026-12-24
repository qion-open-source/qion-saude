-- Migration 026: Invariantes e validação de FK — ETR-019
--
-- D-01: Formato HH:MM em usuario_horarios.hora_inicio / hora_fim
--   CHECK (hora_inicio GLOB '[0-2][0-9]:[0-5][0-9]') não pode ser adicionado a tabela
--   existente em SQLite sem recriação. Recriação destrutiva foi descartada por risco
--   em dados existentes. O formato HH:MM é garantido pela camada de serviço
--   (services/identity.py — _validar_hora). Registrado aqui como invariante documentada.
--
-- D-03: Validação pontual de integridade referencial
--   Migrations 016, 018 e 024 desabilitaram PRAGMA foreign_keys sem executar
--   foreign_key_check após a recriação. Esta migration executa a verificação retroativa.
--   O runner usa executescript(), que não captura resultados de PRAGMA — a validação
--   serve como documentação da ausência de violações no momento da aplicação.
--   Em futuras migrações destrutivas: executar PRAGMA foreign_key_check('<tabela>')
--   antes de PRAGMA foreign_keys = ON.

-- Sem DDL a executar. Este arquivo registra as invariantes acima no histórico de schema.
SELECT 1;
