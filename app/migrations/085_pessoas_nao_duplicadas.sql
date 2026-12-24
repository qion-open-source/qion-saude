-- Migration 085: pares de cadastros que o administrador marcou como "Não é duplicidade" (item 3.6). O par sai da lista
-- de possíveis duplicidades; pessoa_a_id é sempre o menor id. Na mesclagem, as marcas do cadastro que sai são apagadas.
CREATE TABLE pessoas_nao_duplicadas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    pessoa_a_id INTEGER NOT NULL REFERENCES pessoas(id),
    pessoa_b_id INTEGER NOT NULL REFERENCES pessoas(id),
    usuario_id  INTEGER REFERENCES usuarios(id),
    criado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (pessoa_a_id < pessoa_b_id),
    UNIQUE (pessoa_a_id, pessoa_b_id)
);
