-- Migration 079: documento importado do sistema anterior (item 24.4 do Backlog QiON, IMP-10).
-- Importado = histórico somente leitura: não finaliza, não edita, não remove e não imprime; o original assinado
-- fica guardado pela clínica fora do QiON. Documentos criados pela tela ficam com 0.
ALTER TABLE documentos ADD COLUMN importado INTEGER NOT NULL DEFAULT 0 CHECK (importado IN (0, 1));
