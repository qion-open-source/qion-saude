-- Migration 014: Identity — Extensões de Segurança e Configuração
ALTER TABLE usuarios ADD COLUMN requer_troca_senha INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usuarios ADD COLUMN onedrive_conta      TEXT;
ALTER TABLE usuarios ADD COLUMN tentativas_falha    INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usuarios ADD COLUMN bloqueado_ate       TEXT;
