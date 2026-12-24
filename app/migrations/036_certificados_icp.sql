-- Migration 036: Certificados digitais ICP-Brasil (A1/A3)
CREATE TABLE IF NOT EXISTS certificados_icp (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id   INTEGER NOT NULL,
  tipo         TEXT NOT NULL CHECK (tipo IN ('a1', 'a3')),
  alias        TEXT,
  pfx_cifrado  BLOB,
  pkcs11_lib   TEXT,
  slot_index   INTEGER,
  titular      TEXT NOT NULL,
  thumbprint   TEXT NOT NULL,
  validade_ate TEXT NOT NULL,
  ativo        INTEGER NOT NULL DEFAULT 1,
  criado_em    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_cert_icp_usuario ON certificados_icp(usuario_id, ativo);
