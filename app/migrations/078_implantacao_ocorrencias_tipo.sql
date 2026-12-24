-- Migration 078: tipo da ocorrência de implantação, sem valores do pacote (itens 24.22 e 24.23 do Backlog QiON).
-- A mensagem continua com os valores (CPF, nome de arquivo) e só aparece na tela do administrador; o tipo agrupa o
-- diagnóstico e é o que vai no CSV para quem exporta. Ocorrências gravadas antes desta versão ficam sem tipo.
ALTER TABLE implantacao_ocorrencias ADD COLUMN tipo TEXT;
