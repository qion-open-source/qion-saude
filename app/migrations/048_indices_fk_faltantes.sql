CREATE INDEX IF NOT EXISTS idx_documentos_assinado_por ON documentos(assinado_por);
CREATE INDEX IF NOT EXISTS idx_usuarios_pj_ativa ON usuarios(pj_ativa_id);
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_doc_arquivo ON mensagem_fila(doc_arquivo_id);
CREATE INDEX IF NOT EXISTS idx_wapp_audit_mensagem_fila ON wapp_audit_log(mensagem_fila_id);

-- D-03: índices redundantes — já cobertos por UNIQUE/índice composto existente
DROP INDEX IF EXISTS idx_wapp_recv_wamid;
DROP INDEX IF EXISTS idx_wapp_optin_pessoa;
