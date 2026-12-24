-- Migration 081: data e hora dos agendamentos no formato da tela da Agenda, AAAA-MM-DDTHH:MM (item 24.77).
-- A importação gravava AAAA-MM-DD HH:MM:SS e arrastar na Agenda gravava AAAA-MM-DDTHH:MM:SS. A Agenda compara texto:
-- com espaço, o agendamento importado sumia da visão Dia (a do celular) e não contava no conflito de horário.
-- Um único UPDATE para as duas colunas por causa do CHECK (data_hora_inicio < data_hora_fim). Só muda valor com
-- segundos 00; outro valor fica como está, para o corte dos segundos nunca igualar início e fim.
UPDATE agendamentos
   SET data_hora_inicio = CASE
           WHEN data_hora_inicio GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9][ T][0-9][0-9]:[0-9][0-9]:00'
           THEN substr(data_hora_inicio, 1, 10) || 'T' || substr(data_hora_inicio, 12, 5)
           ELSE data_hora_inicio
       END,
       data_hora_fim = CASE
           WHEN data_hora_fim GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9][ T][0-9][0-9]:[0-9][0-9]:00'
           THEN substr(data_hora_fim, 1, 10) || 'T' || substr(data_hora_fim, 12, 5)
           ELSE data_hora_fim
       END
 WHERE data_hora_inicio GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9][ T][0-9][0-9]:[0-9][0-9]:00'
    OR data_hora_fim GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9][ T][0-9][0-9]:[0-9][0-9]:00';
