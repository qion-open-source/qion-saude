-- Migration 020: Responsável principal — corrige dados existentes
-- Para cada paciente sem nenhum responsável marcado como principal,
-- promove o mais antigo (MIN id, ativo = 1) como principal.
UPDATE paciente_responsaveis
SET principal = 1
WHERE id IN (
    SELECT MIN(id)
    FROM paciente_responsaveis
    WHERE ativo = 1
    GROUP BY paciente_id
    HAVING SUM(principal) = 0
);
