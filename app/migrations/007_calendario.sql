-- Migration 007: Calendário (Feriados/Recessos)
-- Tabelas: calendario

CREATE TABLE IF NOT EXISTS calendario (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_por       INTEGER,
    titulo           TEXT    NOT NULL,
    data_programada  TEXT    NOT NULL,
    ativo            INTEGER NOT NULL DEFAULT 1,
    criado_em        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (criado_por) REFERENCES usuarios(id) ON DELETE SET NULL
);
