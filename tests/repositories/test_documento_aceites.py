from app.repositories import documento_aceites as repo


def _seed(conn) -> tuple[int, int]:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr', '00000000000', 'dr@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'p@t.com')")
    conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (1, 2, 'Termo', 'termo', 'x', 'finalizado')"
    )
    doc_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, '', 'envio_documento_aceite')")
    mensagem_fila_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return doc_id, mensagem_fila_id


def test_registrar_insere_e_retorna_true(db_conn):
    doc_id, mid = _seed(db_conn)
    assert repo.registrar(doc_id, mid, "wamid-1", "5511999999999", db_conn) is True
    row = db_conn.execute("SELECT * FROM documento_aceites WHERE documento_id = ?", (doc_id,)).fetchone()
    assert row["wamid"] == "wamid-1"
    assert row["numero"] == "5511999999999"


def test_registrar_duplicado_retorna_false_sem_levantar(db_conn):
    doc_id, mid = _seed(db_conn)
    assert repo.registrar(doc_id, mid, "wamid-dup", "5511999999999", db_conn) is True
    assert repo.registrar(doc_id, mid, "wamid-dup", "5511999999999", db_conn) is False
    total = db_conn.execute("SELECT COUNT(*) AS n FROM documento_aceites WHERE documento_id = ?", (doc_id,)).fetchone()[
        "n"
    ]
    assert total == 1


def _enfileirar_envio(conn, doc_id: int, status: str, finalidade: str = "envio_documento_aceite") -> int:
    conn.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho) VALUES (?, 'impressao', 'doc.pdf')", (doc_id,)
    )
    arq_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade, status, doc_arquivo_id) VALUES (1, '', ?, ?, ?)",
        (finalidade, status, arq_id),
    )
    mensagem_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return mensagem_id


def test_buscar_ultimo_envio_aceite_sem_envio_retorna_none(db_conn):
    doc_id, _ = _seed(db_conn)
    assert repo.buscar_ultimo_envio_aceite(doc_id, db_conn) is None


def test_buscar_ultimo_envio_aceite_ignora_outra_finalidade_cancelado_e_outro_documento(db_conn):
    doc_id, _ = _seed(db_conn)
    db_conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (1, 2, 'Outro', 'termo', 'x', 'finalizado')"
    )
    outro_doc_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _enfileirar_envio(db_conn, doc_id, "enviado", finalidade="envio_documento")
    _enfileirar_envio(db_conn, doc_id, "cancelado")
    _enfileirar_envio(db_conn, outro_doc_id, "enviado")
    assert repo.buscar_ultimo_envio_aceite(doc_id, db_conn) is None


def test_buscar_ultimo_envio_aceite_retorna_o_mais_recente(db_conn):
    doc_id, _ = _seed(db_conn)
    _enfileirar_envio(db_conn, doc_id, "falhou")
    recente_id = _enfileirar_envio(db_conn, doc_id, "enviado")
    row = repo.buscar_ultimo_envio_aceite(doc_id, db_conn)
    assert row["id"] == recente_id
    assert row["status"] == "enviado"


def test_buscar_ultimo_envio_documento_sem_envio_retorna_none(db_conn):
    doc_id, _ = _seed(db_conn)
    assert repo.buscar_ultimo_envio_documento(doc_id, db_conn) is None


def test_buscar_ultimo_envio_documento_ignora_aceite_cancelado_e_outro_documento(db_conn):
    doc_id, _ = _seed(db_conn)
    db_conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (1, 2, 'Outro', 'termo', 'x', 'finalizado')"
    )
    outro_doc_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _enfileirar_envio(db_conn, doc_id, "enviado")
    _enfileirar_envio(db_conn, doc_id, "cancelado", finalidade="envio_documento")
    _enfileirar_envio(db_conn, outro_doc_id, "enviado", finalidade="envio_documento")
    assert repo.buscar_ultimo_envio_documento(doc_id, db_conn) is None


def test_buscar_ultimo_envio_documento_retorna_o_mais_recente(db_conn):
    doc_id, _ = _seed(db_conn)
    _enfileirar_envio(db_conn, doc_id, "falhou", finalidade="envio_documento")
    recente_id = _enfileirar_envio(db_conn, doc_id, "enviado", finalidade="envio_documento")
    row = repo.buscar_ultimo_envio_documento(doc_id, db_conn)
    assert row["id"] == recente_id
    assert row["status"] == "enviado"


def test_buscar_mais_recente_retorna_none_sem_aceite(db_conn):
    doc_id, _ = _seed(db_conn)
    assert repo.buscar_mais_recente(doc_id, db_conn) is None


def test_buscar_mais_recente_retorna_ultimo_aceite(db_conn):
    doc_id, mid = _seed(db_conn)
    repo.registrar(doc_id, mid, "wamid-a", "5511999999999", db_conn)
    repo.registrar(doc_id, mid, "wamid-b", "5511999999999", db_conn)
    mais_recente = repo.buscar_mais_recente(doc_id, db_conn)
    assert mais_recente["wamid"] == "wamid-b"
