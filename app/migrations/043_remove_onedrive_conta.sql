-- Migration 043: usuarios — remove coluna onedrive_conta (OneDrive descontinuado)
-- SQLite 3.35+ suporta DROP COLUMN diretamente. Python 3.12 inclui SQLite >= 3.43.
ALTER TABLE usuarios DROP COLUMN onedrive_conta;
