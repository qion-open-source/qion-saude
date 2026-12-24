-- Migration 017: flag de exibição no formulário de agendamento
ALTER TABLE servicos ADD COLUMN exibir_agendamento INTEGER NOT NULL DEFAULT 0;
