-- Migration 069: registro de uso do codigo de primeiro acesso do /identity/setup
-- (item 19.43). O .env guarda so o hash SHA-256 do codigo (QUION_PRIMEIRO_ACESSO_HASH);
-- esta tabela garante o uso unico: depois do primeiro cadastro, o mesmo hash nao libera
-- outro cadastro no /identity/setup. Um codigo novo exige trocar o hash no .env.

CREATE TABLE IF NOT EXISTS primeiro_acesso_codigos_usados (
    hash_codigo TEXT NOT NULL PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    usado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
