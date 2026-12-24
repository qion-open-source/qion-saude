-- Migration 019: Índice em calendario para datas_bloqueadas()
CREATE INDEX IF NOT EXISTS idx_calendario_tipo_ativo
    ON calendario (tipo, ativo);
