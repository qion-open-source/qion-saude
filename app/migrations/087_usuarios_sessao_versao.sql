-- Migration 087: versão da sessão por usuário (item 19.96). O cookie leva a versão; Sair, Encerrar e a troca de
-- senha somam 1, e as cópias antigas do cookie deixam de entrar.
ALTER TABLE usuarios ADD COLUMN sessao_versao INTEGER NOT NULL DEFAULT 0;
