-- Migration 096: remove usuario_pagamento_config, a tabela das credenciais da SumUp (migration 063), item 22.7.
-- A SumUp nunca entrou em operacao (item 22.2) e a API dela foi descontinuada. As credenciais de pagamento ficam
-- em pagamento_credenciais (migration 094). O indice idx_usuario_pagamento_config_usuario sai junto com a tabela;
-- as linhas de log_auditoria com entidade 'usuario_pagamento_config' ficam como historico.

DROP TABLE IF EXISTS usuario_pagamento_config;
