-- Migration 015: Calendário — tipos de recorrência
-- Adiciona suporte a feriados fixos (FIXO) e móveis baseados na Páscoa (MOVEL)

ALTER TABLE calendario ADD COLUMN tipo TEXT NOT NULL DEFAULT 'PONTUAL'
    CHECK (tipo IN ('PONTUAL', 'FIXO', 'MOVEL'));

ALTER TABLE calendario ADD COLUMN padrao TEXT;
