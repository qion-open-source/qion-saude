-- Migration 039: Adiciona fonte_cabecalho em documentos
-- Permite que cada documento persista a fonte de cabeçalho do modelo de origem
-- (pf | pj | auto), corrigindo bug em que gerar_pdf ignorava essa informação.

ALTER TABLE documentos
    ADD COLUMN fonte_cabecalho TEXT NOT NULL DEFAULT 'auto';
