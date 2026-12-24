-- Migration 068: Progresso por etapa em implantacao_lotes (Fase 6 -- painel de
-- acompanhamento). As colunas guardam a ultima etapa conhecida no momento do
-- commit final (sucesso ou falha) -- registro historico/auditoria, nao o canal
-- de leitura "ao vivo" durante a execucao (ver app/services/implantacao/
-- orquestrador.py para o motivo: a transacao BEGIN IMMEDIATE que envolve todas
-- as etapas so libera o lock de escritor no commit final, entao nenhuma outra
-- conexao consegue enxergar UPDATEs feitos nessas colunas antes disso).

ALTER TABLE implantacao_lotes ADD COLUMN etapa_nome TEXT;
ALTER TABLE implantacao_lotes ADD COLUMN etapa_indice INTEGER;
ALTER TABLE implantacao_lotes ADD COLUMN etapa_total INTEGER;
