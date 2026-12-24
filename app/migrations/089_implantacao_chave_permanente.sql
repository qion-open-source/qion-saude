-- Migration 089: chave permanente do legado, por origem (item 24.45). Cada base legada importada é uma origem,
-- com nome dado pelo administrador. A chave de cada registro fica guardada por origem, para uma nova importação da
-- mesma base pular o que já entrou. Os lotes executados com sucesso antes desta versão viram a origem
-- 'Importação inicial', com as chaves copiadas de implantacao_mapa (o de-para dos profissionais fica de fora).

CREATE TABLE IF NOT EXISTS implantacao_origens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    nome       TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    criado_em  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS implantacao_chaves (
    origem_id     INTEGER NOT NULL,
    entidade      TEXT    NOT NULL,
    chave_legada  TEXT    NOT NULL,
    id_qion       INTEGER NOT NULL,
    lote_id       INTEGER NOT NULL,
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (origem_id, entidade, chave_legada),
    FOREIGN KEY (origem_id) REFERENCES implantacao_origens(id),
    FOREIGN KEY (lote_id) REFERENCES implantacao_lotes(id)
);

ALTER TABLE implantacao_lotes ADD COLUMN origem_id INTEGER REFERENCES implantacao_origens(id);

INSERT INTO implantacao_origens (nome)
SELECT 'Importação inicial'
WHERE EXISTS (SELECT 1 FROM implantacao_lotes WHERE modo = 'executar' AND status = 'concluido');

UPDATE implantacao_lotes
SET origem_id = (SELECT id FROM implantacao_origens WHERE nome = 'Importação inicial')
WHERE modo = 'executar' AND status = 'concluido';

INSERT OR IGNORE INTO implantacao_chaves (origem_id, entidade, chave_legada, id_qion, lote_id)
SELECT l.origem_id, m.entidade, m.chave_legada, m.id_qion, m.lote_id
FROM implantacao_mapa m
JOIN implantacao_lotes l ON l.id = m.lote_id
WHERE l.origem_id IS NOT NULL
  AND m.entidade IN ('pessoas', 'pacientes', 'operadoras', 'agendamentos', 'prontuarios', 'documentos')
ORDER BY m.lote_id, m.id;
