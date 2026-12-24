-- Migration 084: marcas da mesclagem de cadastros (itens 3.4 e 3.5). Preenchidas só no cadastro (e no paciente) que
-- saiu, apontando para o que ficou; o que saiu não é apagado.

ALTER TABLE pessoas ADD COLUMN mesclada_em_id INTEGER REFERENCES pessoas(id);
ALTER TABLE pacientes ADD COLUMN mesclado_em_id INTEGER REFERENCES pacientes(id);
