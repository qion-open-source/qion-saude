-- Migration 098: tentativas de login por e-mail digitado e endereço de origem (item 25.5 do painel Backlog QiON).
-- O bloqueio deixa de valer para a conta inteira: quem sabe o e-mail de um usuário fecha só o próprio endereço, e
-- e-mail sem conta conta do mesmo jeito (a resposta não diz se a conta existe). chave = sha256 do e-mail e do
-- endereço; nenhum dos dois fica em claro. Linhas sem mudança há mais de um dia são apagadas no login seguinte.
-- As colunas usuarios.tentativas_falha e usuarios.bloqueado_ate ficam sem uso.
CREATE TABLE IF NOT EXISTS tentativas_login (
    chave         TEXT    PRIMARY KEY,
    tentativas    INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
    bloqueado_ate TEXT,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
