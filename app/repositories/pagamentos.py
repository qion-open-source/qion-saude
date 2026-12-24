import sqlite3

# ── colunas de gateway na própria transação ────────────────────────────────


_COLS_GATEWAY = (
    "gateway_nome",
    "gateway_cobranca_id",
    "gateway_link_pagamento",
    "gateway_link_token",
    "gateway_status_bruto",
)


def buscar_gateway_transacao(transacao_id: int, conn: sqlite3.Connection):
    # O emissor vem junto (item 22.6): a trilha de auditoria da cobrança mostra por qual conta ela saiu.
    return conn.execute(
        f"SELECT id, status, {', '.join(_COLS_GATEWAY)}, pagamento_credencial_id, emissor_tipo "
        "FROM transacoes_financeiras WHERE id = ?",
        (transacao_id,),
    ).fetchone()


def atualizar_gateway_transacao(transacao_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE transacoes_financeiras SET
            gateway_nome = ?, gateway_cobranca_id = ?, gateway_link_pagamento = ?,
            gateway_link_token = ?, gateway_status_bruto = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados.get("gateway_nome"),
            dados.get("gateway_cobranca_id"),
            dados.get("gateway_link_pagamento"),
            dados.get("gateway_link_token"),
            dados.get("gateway_status_bruto"),
            transacao_id,
        ),
    )


def buscar_transacao_por_cobranca_da_credencial(credencial_id: int, gateway_cobranca_id: str, conn: sqlite3.Connection):
    # A cobrança só vale para a conta que a emitiu (item 22.6): o aviso de uma conta não mexe em lançamento de outra.
    return conn.execute(
        "SELECT * FROM transacoes_financeiras WHERE pagamento_credencial_id = ? AND gateway_cobranca_id = ?",
        (credencial_id, gateway_cobranca_id),
    ).fetchone()


def buscar_cobranca_em_aberto_da_credencial(credencial_id: int, conn: sqlite3.Connection) -> str | None:
    # A mais recente que esta credencial emitiu num lançamento ainda pendente (item 22.6, troca de chave). O sistema
    # só sabe que ela foi paga ou removida no Asaas quando o aviso chega ou quando a cobrança é limpa.
    row = conn.execute(
        "SELECT gateway_cobranca_id FROM transacoes_financeiras "
        "WHERE pagamento_credencial_id = ? AND gateway_cobranca_id IS NOT NULL AND status = 'pendente' "
        "ORDER BY id DESC LIMIT 1",
        (credencial_id,),
    ).fetchone()
    return row["gateway_cobranca_id"] if row else None


def buscar_transacao_por_gateway_link_token(token: str, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT * FROM transacoes_financeiras WHERE gateway_link_token = ?",
        (token,),
    ).fetchone()


def atualizar_gateway_status_bruto(transacao_id: int, status_bruto: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE transacoes_financeiras SET gateway_status_bruto = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (status_bruto, transacao_id),
    )


# ── cobranças que o lançamento já teve e foram limpas (item 1.32) ────────────


def registrar_cobranca_anterior(
    transacao_id: int,
    gateway_nome: str,
    gateway_cobranca_id: str,
    usuario_id: int | None,
    conn: sqlite3.Connection,
    gateway_status_bruto: str | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO cobrancas_anteriores
            (transacao_id, gateway_nome, gateway_cobranca_id, limpa_por, gateway_status_bruto)
        VALUES (?, ?, ?, ?, ?)
        """,
        (transacao_id, gateway_nome, gateway_cobranca_id, usuario_id, gateway_status_bruto),
    )
    return cur.lastrowid


def buscar_cobranca_anterior(gateway_nome: str, gateway_cobranca_id: str, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT * FROM cobrancas_anteriores WHERE gateway_nome = ? AND gateway_cobranca_id = ?",
        (gateway_nome, gateway_cobranca_id),
    ).fetchone()


def buscar_cobranca_anterior_por_id(cobranca_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM cobrancas_anteriores WHERE id = ?", (cobranca_id,)).fetchone()


def existe_baixa_por_cobranca_anterior(transacao_id: int, conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM cobrancas_anteriores WHERE transacao_id = ? AND resultado = 'baixa_aplicada'",
            (transacao_id,),
        ).fetchone()
        is not None
    )


def registrar_status_cobranca_anterior(cobranca_id: int, status_bruto: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE cobrancas_anteriores SET gateway_status_bruto = ? WHERE id = ?",
        (status_bruto, cobranca_id),
    )


def registrar_pagamento_cobranca_anterior(
    cobranca_id: int, status_bruto: str | None, resultado: str, conn: sqlite3.Connection
) -> None:
    conn.execute(
        "UPDATE cobrancas_anteriores SET gateway_status_bruto = ?, pago_em = CURRENT_TIMESTAMP, resultado = ? "
        "WHERE id = ?",
        (status_bruto, resultado, cobranca_id),
    )


# ── eventos de webhook: marca do tratamento ──────────────────────────────────


def marcar_webhook_processado(evento_id: int, conn: sqlite3.Connection, erro: str | None = None) -> None:
    conn.execute(
        "UPDATE pagamento_webhook_eventos SET processado_em = CURRENT_TIMESTAMP, erro = ? WHERE id = ?",
        (erro, evento_id),
    )


def apagar_eventos_webhook_tratados_antigos(conn: sqlite3.Connection) -> int:
    # Item 14.7: o não tratado fica (a entrega seguinte ainda o trata); o Asaas só reentrega evento de até 14 dias.
    cur = conn.execute(
        "DELETE FROM pagamento_webhook_eventos "
        "WHERE processado_em IS NOT NULL AND criado_em < datetime('now', '-90 days')"
    )
    return cur.rowcount


# ── empresas de pagamento e credenciais por titular (troca SumUp → Asaas, item 22.4) ────────────


def criar_empresa(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO pagamento_empresas (nome, cnpj, provedor, site, observacoes) VALUES (?, ?, ?, ?, ?)",
        (dados["nome"], dados.get("cnpj"), dados["provedor"], dados.get("site"), dados.get("observacoes")),
    )
    return cur.lastrowid


def atualizar_empresa(empresa_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    # Não mexe em ativo (item 22.5): editar a empresa não a religa; ligar e desligar é de definir_empresa_ativa.
    conn.execute(
        """
        UPDATE pagamento_empresas SET
            nome = ?, cnpj = ?, site = ?, observacoes = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (dados["nome"], dados.get("cnpj"), dados.get("site"), dados.get("observacoes"), empresa_id),
    )


def definir_empresa_ativa(empresa_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pagamento_empresas SET ativo = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (1 if ativo else 0, empresa_id),
    )


def buscar_empresa(empresa_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM pagamento_empresas WHERE id = ?", (empresa_id,)).fetchone()


def listar_empresas_ativas(conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT * FROM pagamento_empresas WHERE ativo = 1 ORDER BY nome, id").fetchall()


def _filtro_empresas(busca: str | None) -> tuple[str, list]:
    if not busca:
        return "", []
    termo = f"%{busca}%"
    return "WHERE normalize(nome) LIKE normalize(?) OR cnpj LIKE ?", [termo, termo]


def contar_empresas(conn: sqlite3.Connection, busca: str | None = None) -> int:
    where, params = _filtro_empresas(busca)
    return conn.execute(f"SELECT COUNT(*) FROM pagamento_empresas {where}", params).fetchone()[0]


def listar_empresas(conn: sqlite3.Connection, busca: str | None = None, offset: int = 0, limit: int = 10) -> list:
    where, params = _filtro_empresas(busca)
    return conn.execute(
        f"SELECT * FROM pagamento_empresas {where} ORDER BY nome, id LIMIT ? OFFSET ?", params + [limit, offset]
    ).fetchall()


def contar_credenciais_ativas_da_empresa(empresa_id: int, conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM pagamento_credenciais WHERE empresa_id = ? AND ativo = 1", (empresa_id,)
    ).fetchone()[0]


def criar_credencial(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO pagamento_credenciais
            (empresa_id, usuario_id, titular_tipo, pessoa_juridica_id, api_key_cifrada, webhook_token_cifrado,
             webhook_id_publico, ambiente)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["empresa_id"],
            dados["usuario_id"],
            dados["titular_tipo"],
            dados.get("pessoa_juridica_id"),
            dados["api_key_cifrada"],
            dados.get("webhook_token_cifrado"),
            dados["webhook_id_publico"],
            dados.get("ambiente", "producao"),
        ),
    )
    return cur.lastrowid


def trocar_chave_credencial(credencial_id: int, api_key_cifrada: str, conn: sqlite3.Connection) -> None:
    # Só a chave (item 22.5): o token e o id do webhook são de gravar_webhook_credencial e não se perdem aqui.
    conn.execute(
        "UPDATE pagamento_credenciais SET api_key_cifrada = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (api_key_cifrada, credencial_id),
    )


def gravar_webhook_credencial(
    credencial_id: int, webhook_token_cifrado: str, gateway_webhook_id: str, conn: sqlite3.Connection
) -> None:
    conn.execute(
        "UPDATE pagamento_credenciais SET webhook_token_cifrado = ?, gateway_webhook_id = ?, "
        "atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (webhook_token_cifrado, gateway_webhook_id, credencial_id),
    )


def gravar_token_webhook_credencial(credencial_id: int, webhook_token_cifrado: str, conn: sqlite3.Connection) -> None:
    # Só o token (item 22.6): ele é gravado antes de ir ao Asaas e vale em todas as ativações seguintes.
    conn.execute(
        "UPDATE pagamento_credenciais SET webhook_token_cifrado = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (webhook_token_cifrado, credencial_id),
    )


def esquecer_registro_webhook_credencial(credencial_id: int, conn: sqlite3.Connection) -> None:
    # Chave trocada (item 22.6): o registro era da conta da chave antiga; o token fica para a próxima ativação.
    conn.execute(
        "UPDATE pagamento_credenciais SET gateway_webhook_id = NULL, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (credencial_id,),
    )


def ativar_credencial(credencial_id: int, conn: sqlite3.Connection) -> None:
    # Até uma credencial PF e uma PJ ativas por usuário (índice parcial da migration 094).
    conn.execute(
        """
        UPDATE pagamento_credenciais SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP
        WHERE ativo = 1 AND id <> ?
          AND (usuario_id, titular_tipo) = (SELECT usuario_id, titular_tipo FROM pagamento_credenciais WHERE id = ?)
        """,
        (credencial_id, credencial_id),
    )
    conn.execute(
        "UPDATE pagamento_credenciais SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (credencial_id,),
    )


def desativar_credencial(credencial_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pagamento_credenciais SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (credencial_id,),
    )


_SELECT_CREDENCIAL = """
    SELECT c.*, e.nome AS empresa_nome, e.provedor
    FROM pagamento_credenciais c
    JOIN pagamento_empresas e ON e.id = c.empresa_id
"""


def buscar_credencial(credencial_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_CREDENCIAL} WHERE c.id = ?", (credencial_id,)).fetchone()


def listar_credenciais_do_usuario(usuario_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        f"{_SELECT_CREDENCIAL} WHERE c.usuario_id = ? ORDER BY c.titular_tipo, c.id", (usuario_id,)
    ).fetchall()


def buscar_credencial_ativa(usuario_id: int, titular_tipo: str, conn: sqlite3.Connection):
    return conn.execute(
        f"{_SELECT_CREDENCIAL} WHERE c.usuario_id = ? AND c.titular_tipo = ? AND c.ativo = 1",
        (usuario_id, titular_tipo),
    ).fetchone()


def listar_ids_credenciais_pj(usuario_id: int, conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        "SELECT id FROM pagamento_credenciais WHERE usuario_id = ? AND titular_tipo = 'pj' ORDER BY id", (usuario_id,)
    ).fetchall()
    return [row["id"] for row in rows]


def transferir_credenciais_pj(usuario_id_atual: int, usuario_id_novo: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE pagamento_credenciais SET usuario_id = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE usuario_id = ? AND titular_tipo = 'pj'
        """,
        (usuario_id_novo, usuario_id_atual),
    )


def buscar_credencial_por_webhook_id_publico(webhook_id_publico: str, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_CREDENCIAL} WHERE c.webhook_id_publico = ?", (webhook_id_publico,)).fetchone()


# ── cliente de cada pessoa na conta do emissor, eventos por credencial e envios por canal ───────


def buscar_cliente_gateway(pessoa_id: int, credencial_id: int, conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT cliente_id FROM pessoa_gateway_clientes WHERE pessoa_id = ? AND credencial_id = ?",
        (pessoa_id, credencial_id),
    ).fetchone()
    return row["cliente_id"] if row else None


def gravar_cliente_gateway(pessoa_id: int, credencial_id: int, cliente_id: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO pessoa_gateway_clientes (pessoa_id, credencial_id, cliente_id) VALUES (?, ?, ?)
        ON CONFLICT (pessoa_id, credencial_id) DO UPDATE SET
            cliente_id = excluded.cliente_id, atualizado_em = CURRENT_TIMESTAMP
        """,
        (pessoa_id, credencial_id, cliente_id),
    )


def registrar_webhook_evento_credencial(
    credencial_id: int, evento_id: str, cobranca_id: str, payload_cifrado: str, conn: sqlite3.Connection
) -> int | None:
    # O Asaas entrega "pelo menos uma vez": o evento repetido da mesma credencial não grava e volta None.
    cur = conn.execute(
        """
        INSERT INTO pagamento_webhook_eventos (gateway_nome, credencial_id, evento_id, checkout_id, payload_cifrado)
        VALUES ('asaas', ?, ?, ?, ?)
        ON CONFLICT (credencial_id, evento_id) WHERE evento_id IS NOT NULL DO NOTHING
        """,
        (credencial_id, evento_id, cobranca_id, payload_cifrado),
    )
    return cur.lastrowid if cur.rowcount else None


def buscar_evento_pendente_da_credencial(credencial_id: int, evento_id: str, conn: sqlite3.Connection):
    # Evento gravado e ainda sem tratamento (item 22.6): a entrega anterior falhou no meio e o Asaas mandou de novo.
    return conn.execute(
        "SELECT id FROM pagamento_webhook_eventos WHERE credencial_id = ? AND evento_id = ? AND processado_em IS NULL",
        (credencial_id, evento_id),
    ).fetchone()


def definir_emissor_transacao(transacao_id: int, credencial_id: int | None, conn: sqlite3.Connection) -> None:
    # O tipo do emissor é sempre o do titular da credencial (item 22.6); sem credencial, os dois campos ficam vazios.
    conn.execute(
        "UPDATE transacoes_financeiras SET pagamento_credencial_id = ?, "
        "emissor_tipo = (SELECT titular_tipo FROM pagamento_credenciais WHERE id = ?), "
        "atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (credencial_id, credencial_id, transacao_id),
    )


def registrar_cobranca_envio(transacao_id: int, dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO cobranca_envios (transacao_id, canal, status, detalhe, mensagem_ref) VALUES (?, ?, ?, ?, ?)",
        (transacao_id, dados["canal"], dados["status"], dados.get("detalhe"), dados.get("mensagem_ref")),
    )
    return cur.lastrowid


def listar_cobranca_envios(transacao_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT * FROM cobranca_envios WHERE transacao_id = ? ORDER BY id", (transacao_id,)).fetchall()
