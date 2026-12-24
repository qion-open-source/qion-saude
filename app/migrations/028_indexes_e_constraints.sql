-- Migration 028: Índices de FK ausentes e índices únicos parciais — ETR-026 Wave 2

-- D-03: idx ausente em agendamento_servicos.agendamento_id
-- ON DELETE CASCADE em agendamentos exige full scan nesta tabela sem o índice.
CREATE INDEX IF NOT EXISTS idx_agendamento_servicos_agend
    ON agendamento_servicos (agendamento_id);

-- D-04: idx ausente em agendamento_anexos.agendamento_id
-- Mesmo problema de cascade + queries de listagem por agendamento.
CREATE INDEX IF NOT EXISTS idx_agendamento_anexos_agend
    ON agendamento_anexos (agendamento_id);

-- D-05: idx ausente em prontuario_anexos.prontuario_id
-- Após migration 027 (1-para-N), um agendamento pode ter múltiplos prontuários;
-- cada prontuário com múltiplos anexos faz full scan sem este índice.
CREATE INDEX IF NOT EXISTS idx_prontuario_anexos_pront
    ON prontuario_anexos (prontuario_id);

-- D-11: documentos.numero_documento sem UNIQUE
-- Índice parcial exclui NULLs (número de documento é opcional).
CREATE UNIQUE INDEX IF NOT EXISTS uq_documentos_numero
    ON documentos (numero_documento)
    WHERE numero_documento IS NOT NULL;

-- D-12: paciente_responsaveis — mais de um principal ativo por paciente é possível.
-- Passo 1: normaliza dados existentes — mantém apenas o registro de menor id como
-- principal para cada paciente que tiver múltiplos ativos com principal = 1.
UPDATE paciente_responsaveis
SET principal = 0
WHERE ativo = 1
  AND principal = 1
  AND id NOT IN (
      SELECT MIN(id)
      FROM paciente_responsaveis
      WHERE ativo = 1 AND principal = 1
      GROUP BY paciente_id
  );

-- Passo 2: índice único parcial impede recorrência estruturalmente.
CREATE UNIQUE INDEX IF NOT EXISTS uq_responsavel_principal_ativo
    ON paciente_responsaveis (paciente_id)
    WHERE principal = 1 AND ativo = 1;

-- D-13 (corrigido em 2026-11-03, item 24.5): tipos_compativeis (documentos, documento_modelos) é
-- texto livre em TEXT (ex.: "laudo, declaracao"), usado na busca; não é JSON nem é validado.
