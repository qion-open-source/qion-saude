-- Migration 080: descarte autorizado das linhas com erro do pacote de implantação (item 24.47 do Backlog QiON).
-- O servidor segue exigindo zero erro para executar; a linha com erro só sai do pacote com o nome de quem autorizou na
-- clínica e o registro do que saiu. registro guarda a linha como estava no arquivo, para corrigir e importar depois.
CREATE TABLE IF NOT EXISTS implantacao_descartes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id             INTEGER NOT NULL,
    pacote_hash_antes   TEXT    NOT NULL,
    pacote_hash_depois  TEXT    NOT NULL,
    autorizado_por      TEXT    NOT NULL,
    usuario_id          INTEGER NOT NULL,
    linhas_erro         INTEGER NOT NULL,
    linhas_cascata      INTEGER NOT NULL,
    criado_em           TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (lote_id) REFERENCES implantacao_lotes(id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);

CREATE TABLE IF NOT EXISTS implantacao_descarte_linhas (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    descarte_id  INTEGER NOT NULL,
    arquivo      TEXT    NOT NULL,
    linha        INTEGER NOT NULL,
    motivo       TEXT    NOT NULL CHECK (motivo IN ('erro', 'cascata')),
    tipo         TEXT    NOT NULL,
    cabecalho    TEXT    NOT NULL,
    registro     TEXT    NOT NULL,
    FOREIGN KEY (descarte_id) REFERENCES implantacao_descartes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_implantacao_descartes_hash_depois
    ON implantacao_descartes (pacote_hash_depois);
CREATE INDEX IF NOT EXISTS idx_implantacao_descarte_linhas_descarte
    ON implantacao_descarte_linhas (descarte_id, id);
