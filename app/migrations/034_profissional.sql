-- Migration 034: Dados profissionais do usuário (ocupação, especialidade, identidade, rubrica)
CREATE TABLE IF NOT EXISTS profissional (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  usuario_id        INTEGER NOT NULL UNIQUE,
  ocupacao          TEXT,
  especialidade     TEXT,
  identidade        TEXT,
  assinatura_imagem TEXT,
  ativo             INTEGER NOT NULL DEFAULT 1,
  criado_em         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  atualizado_em     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);
