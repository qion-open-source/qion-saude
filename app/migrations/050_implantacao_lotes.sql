-- Migration 050: Infraestrutura de auditoria e de-para do pipeline de implantação
-- (Fluxo 2 — Migração Técnica de Sistema Legado)

CREATE TABLE IF NOT EXISTS implantacao_lotes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    iniciado_em    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finalizado_em  TEXT,
    modo           TEXT    NOT NULL CHECK (modo IN ('dry_run', 'executar')),
    status         TEXT    NOT NULL DEFAULT 'em_andamento'
                   CHECK (status IN ('em_andamento', 'concluido', 'falhou')),
    pacote_hash    TEXT    NOT NULL,
    resumo_json    TEXT
);

CREATE TABLE IF NOT EXISTS implantacao_mapa (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id       INTEGER NOT NULL,
    entidade      TEXT    NOT NULL,
    chave_legada  TEXT    NOT NULL,
    id_qion       INTEGER NOT NULL,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (lote_id) REFERENCES implantacao_lotes(id) ON DELETE CASCADE,
    UNIQUE (lote_id, entidade, chave_legada)
);

CREATE TABLE IF NOT EXISTS implantacao_ocorrencias (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id     INTEGER NOT NULL,
    entidade    TEXT    NOT NULL,
    linha       INTEGER,
    severidade  TEXT    NOT NULL CHECK (severidade IN ('erro', 'aviso', 'info')),
    campo       TEXT,
    mensagem    TEXT    NOT NULL,
    criado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (lote_id) REFERENCES implantacao_lotes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_implantacao_mapa_lookup
    ON implantacao_mapa (lote_id, entidade, chave_legada);
CREATE INDEX IF NOT EXISTS idx_implantacao_ocorrencias_lote
    ON implantacao_ocorrencias (lote_id, entidade);
