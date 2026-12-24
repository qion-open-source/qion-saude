-- Migration 033: adiciona coluna assinado_por em documentos
ALTER TABLE documentos ADD COLUMN assinado_por INTEGER
    REFERENCES usuarios(id) ON DELETE SET NULL;
