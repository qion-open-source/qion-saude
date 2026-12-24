-- Migration 051: Multiusuário — papéis (administrador/profissional/colaborador),
-- convites de cadastro e WhatsApp exclusivo do administrador.
--
-- Contexto (decisões confirmadas, docs/especificacao_identity_multiusuario.md):
-- QiON passa a suportar múltiplos usuários atendendo a UM ÚNICO conjunto de
-- pacientes compartilhado. NÃO recebem escopo por usuario_id nesta migration —
-- permanecem globais, como já são hoje — as tabelas: pessoas, pacientes,
-- paciente_responsaveis, servicos, prontuario_modelos, documento_modelos (D1),
-- calendario (feriados/recessos, D1) e wapp_optin (D2 — consentimento é do
-- paciente, não do número que o contata).
--
-- O que muda nesta migration:
--   1. usuarios.papel — três papéis: administrador, profissional, colaborador.
--      Só pode haver UM administrador por instância (índice único parcial).
--   2. convites_usuario — cadastro de novo usuário só ocorre por convite gerado
--      por um administrador ou colaborador (exceto o próprio primeiro usuário,
--      via /identity/setup, que continua sendo o único cadastro auto-serviço
--      permitido, e que sempre nasce administrador).
--   3. usuario_whatsapp_config — REVISÃO: a integração com o WhatsApp Business
--      é EXCLUSIVA do usuário administrador (e só pode haver um). A tabela
--      mantém o FK a usuarios (para sobreviver a uma eventual troca de quem
--      ocupa o papel administrador), mas a aplicação só deve permitir
--      leitura/escrita quando usuario_id = id do administrador vigente — não
--      há mais previsão de múltiplos usuarios com config própria.
--   4. mensagem_fila — ganha usuario_id (quem originou o envio, para
--      auditoria/RBAC — a credencial usada para o envio em si é sempre a do
--      administrador, ver usuario_whatsapp_config). Recriação de tabela por
--      causa das CHECK constraints, no padrão já usado nas migrations
--      029/040/041.
--   5. wapp_mensagens_recebidas / wapp_templates — ganham referência ao número/
--      WABA Meta (wapp_phone_id / wapp_waba_id) só como metadado de auditoria
--      (qual número recebeu/sincronizou) — não é mais chave de
--      compartilhamento entre múltiplos usuarios, já que só o administrador
--      tem WhatsApp configurado.

PRAGMA foreign_keys = OFF;
BEGIN;

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. Papel do usuário — administrador (único) / profissional / colaborador
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE usuarios ADD COLUMN papel TEXT NOT NULL DEFAULT 'profissional'
    CHECK (papel IN ('administrador','profissional','colaborador'));

-- Em bancos já existentes (instalação atual, um único usuário), promove o
-- usuário de menor id a administrador. Em bancos novos, o /identity/setup
-- passa a gravar papel='administrador' explicitamente no primeiro cadastro.
UPDATE usuarios SET papel = 'administrador'
WHERE id = (SELECT MIN(id) FROM usuarios);

-- Garante, a nível de banco, que nunca existam dois administradores
-- simultâneos — a troca de papel (revogar de um, promover outro) deve ser
-- feita em uma única transação na camada de serviço para não violar este
-- índice mesmo momentaneamente entre duas escritas concorrentes.
CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_administrador_unico
    ON usuarios(papel) WHERE papel = 'administrador';

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. Convites de cadastro
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS convites_usuario (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    token             TEXT    NOT NULL UNIQUE,
    email             TEXT    NOT NULL,
    papel             TEXT    NOT NULL DEFAULT 'profissional'
                      CHECK (papel IN ('profissional','colaborador')),
    criado_por        INTEGER NOT NULL,
    expira_em         TEXT    NOT NULL,
    usado_em          TEXT,
    usuario_criado_id INTEGER,
    revogado_em       TEXT,
    criado_em         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (criado_por)        REFERENCES usuarios(id) ON DELETE RESTRICT,
    FOREIGN KEY (usuario_criado_id) REFERENCES usuarios(id) ON DELETE SET NULL,
    CHECK (usado_em IS NULL OR usuario_criado_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_convites_usuario_email      ON convites_usuario(email);
CREATE INDEX IF NOT EXISTS idx_convites_usuario_criado_por ON convites_usuario(criado_por);
CREATE INDEX IF NOT EXISTS idx_convites_usuario_expira     ON convites_usuario(expira_em);

-- ─────────────────────────────────────────────────────────────────────────────
-- 3. WhatsApp — configuração exclusiva do administrador
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS usuario_whatsapp_config (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id          INTEGER NOT NULL UNIQUE,
    wapp_phone_id       TEXT    NOT NULL,
    wapp_waba_id        TEXT,
    wapp_token_cifrado  TEXT,
    wapp_verify_token   TEXT,
    wapp_webhook_secret TEXT,
    ativo               INTEGER NOT NULL DEFAULT 1,
    criado_em           TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

-- Índice único adicional (aplicação, não SQLite): a service layer deve
-- garantir usuario_id = id do usuário com papel='administrador' antes de
-- gravar aqui — CHECK entre tabelas não é suportado nativamente pelo SQLite.
CREATE INDEX IF NOT EXISTS idx_usuario_wapp_phone ON usuario_whatsapp_config(wapp_phone_id);
CREATE INDEX IF NOT EXISTS idx_usuario_wapp_waba  ON usuario_whatsapp_config(wapp_waba_id);

-- ─────────────────────────────────────────────────────────────────────────────
-- 4. mensagem_fila — adiciona usuario_id (recriação por causa das CHECK)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE mensagem_fila_new (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id      INTEGER NOT NULL,
    pessoa_id       INTEGER,
    corpo           TEXT    NOT NULL,
    anexos          TEXT    DEFAULT '[]',
    agendado_para   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tentativas      INTEGER NOT NULL DEFAULT 0     CHECK (tentativas >= 0),
    max_tentativas  INTEGER NOT NULL DEFAULT 3     CHECK (max_tentativas > 0),
    status          TEXT    NOT NULL DEFAULT 'pendente'
                    CHECK (status IN ('pendente','processando','enviado','falhou','cancelado')),
    erro_mensagem   TEXT,
    enviado_em      TEXT,
    cancelado_em    TEXT,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    wamid           TEXT,
    tipo            TEXT    NOT NULL DEFAULT 'texto'
                    CHECK (tipo IN ('texto','template','midia')),
    template_nome   TEXT,
    template_params TEXT    NOT NULL DEFAULT '{}',
    numero_destino  TEXT,
    doc_arquivo_id  INTEGER REFERENCES documentos_arquivos(id) ON DELETE SET NULL,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE RESTRICT,
    FOREIGN KEY (pessoa_id)  REFERENCES pessoas(id)  ON DELETE RESTRICT
);

-- Backfill: instalações existentes têm um único usuário ativo (o mesmo
-- promovido a administrador acima) — todas as mensagens já enfileiradas
-- passam a pertencer a ele.
INSERT INTO mensagem_fila_new
    (id, usuario_id, pessoa_id, corpo, anexos, agendado_para, tentativas, max_tentativas,
     status, erro_mensagem, enviado_em, cancelado_em, criado_em, wamid,
     tipo, template_nome, template_params, numero_destino, doc_arquivo_id)
SELECT
     id, (SELECT MIN(id) FROM usuarios), pessoa_id, corpo, anexos, agendado_para,
     tentativas, max_tentativas, status, erro_mensagem, enviado_em, cancelado_em,
     criado_em, wamid, tipo, template_nome, template_params, numero_destino, doc_arquivo_id
FROM mensagem_fila;

DROP TABLE mensagem_fila;
ALTER TABLE mensagem_fila_new RENAME TO mensagem_fila;

CREATE UNIQUE INDEX IF NOT EXISTS uq_mensagem_fila_wamid
    ON mensagem_fila(wamid) WHERE wamid IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_agendado_para ON mensagem_fila(agendado_para);
CREATE INDEX IF NOT EXISTS idx_mensagem_fila_usuario       ON mensagem_fila(usuario_id, status);

-- ─────────────────────────────────────────────────────────────────────────────
-- 5. wapp_mensagens_recebidas / wapp_templates — número/WABA de origem
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE wapp_mensagens_recebidas ADD COLUMN wapp_phone_id TEXT;
CREATE INDEX IF NOT EXISTS idx_wapp_recv_phone ON wapp_mensagens_recebidas(wapp_phone_id);

ALTER TABLE wapp_templates ADD COLUMN wapp_waba_id TEXT;
CREATE INDEX IF NOT EXISTS idx_wapp_tpl_waba ON wapp_templates(wapp_waba_id);

PRAGMA foreign_key_check('mensagem_fila');
PRAGMA foreign_key_check('convites_usuario');
PRAGMA foreign_key_check('usuario_whatsapp_config');

COMMIT;
PRAGMA foreign_keys = ON;
