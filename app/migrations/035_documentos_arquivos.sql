-- Migration 035: Artefatos de arquivo por documento (impressão PDF, assinatura ICP)
CREATE TABLE IF NOT EXISTS documentos_arquivos (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  documento_id  INTEGER NOT NULL,
  tipo          TEXT NOT NULL CHECK (tipo IN ('impressao','assinado_icp')),
  caminho       TEXT NOT NULL,
  hash          TEXT,
  criado_em     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (documento_id) REFERENCES documentos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_doc_arq_documento ON documentos_arquivos(documento_id);
