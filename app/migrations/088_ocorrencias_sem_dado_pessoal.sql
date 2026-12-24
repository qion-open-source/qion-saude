-- Migration 088: as ocorrências da importação deixam de guardar dado pessoal no texto (item 24.66). A
-- mensagem das já gravadas com CPF, data de nascimento ou telefone passa a ser o tipo, o mesmo texto sem o valor.
UPDATE implantacao_ocorrencias
SET mensagem = tipo
WHERE mensagem <> tipo
  AND (
    tipo IN (
      'CPF sem dígitos — importado sem CPF',
      'CPF não passou na validação — importado assim mesmo; corrija no cadastro',
      'CPF já cadastrado — vinculado à pessoa existente, dados não sobrescritos',
      'Telefone inválido — opt-in de WhatsApp não registrado'
    )
    OR (tipo = 'Data inválida — use AAAA-MM-DD' AND campo = 'data_nascimento')
  );
