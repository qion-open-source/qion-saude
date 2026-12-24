from app.repositories import implantacao as repo
from tests.conftest import criar_usuario_com_papel


def test_criar_e_finalizar_lote(db_conn):
    lote_id = repo.criar_lote("dry_run", "abc123", db_conn)
    db_conn.commit()
    repo.finalizar_lote(lote_id, "concluido", '{"inseridos": 1}', db_conn)
    db_conn.commit()
    row = db_conn.execute(
        "SELECT status, resumo_json, finalizado_em FROM implantacao_lotes WHERE id = ?", (lote_id,)
    ).fetchone()
    assert row["status"] == "concluido"
    assert row["resumo_json"] == '{"inseridos": 1}'
    assert row["finalizado_em"] is not None


def test_registrar_e_resolver_mapa(db_conn):
    lote_id = repo.criar_lote("dry_run", "hash1", db_conn)
    db_conn.commit()
    repo.registrar_mapa(lote_id, "pessoas", "LEG-1", 42, db_conn)
    db_conn.commit()
    assert repo.resolver_id_qion("pessoas", "LEG-1", lote_id, db_conn) == 42
    assert repo.resolver_id_qion("pessoas", "LEG-inexistente", lote_id, db_conn) is None


def test_registrar_mapa_upsert_na_mesma_chave(db_conn):
    lote_id = repo.criar_lote("dry_run", "hash2", db_conn)
    db_conn.commit()
    repo.registrar_mapa(lote_id, "pacientes", "LEG-2", 1, db_conn)
    repo.registrar_mapa(lote_id, "pacientes", "LEG-2", 2, db_conn)
    db_conn.commit()
    assert repo.resolver_id_qion("pacientes", "LEG-2", lote_id, db_conn) == 2


def test_registrar_e_listar_ocorrencias(db_conn):
    lote_id = repo.criar_lote("dry_run", "hash3", db_conn)
    db_conn.commit()
    repo.registrar_ocorrencia(lote_id, "agendamentos", "erro", "CPF duplicado", db_conn, linha=3, campo="cpf")
    repo.registrar_ocorrencia(lote_id, "agendamentos", "aviso", "Sobreposição de horário", db_conn)
    db_conn.commit()
    ocorrencias = repo.listar_ocorrencias_por_lote(lote_id, db_conn)
    assert len(ocorrencias) == 2
    assert ocorrencias[0]["severidade"] == "erro"
    assert ocorrencias[0]["linha"] == 3
    assert ocorrencias[1]["severidade"] == "aviso"


def test_ocorrencia_grava_e_devolve_o_tipo(db_conn):
    lote_id = repo.criar_lote("dry_run", "hash-tipo", db_conn)
    db_conn.commit()
    repo.registrar_ocorrencia(lote_id, "pessoas", "aviso", "CPF 123 inválido", db_conn, campo="cpf", tipo="T")
    repo.registrar_ocorrencia(lote_id, "pessoas", "aviso", "Sem tipo", db_conn)
    db_conn.commit()
    ocorrencias = repo.listar_ocorrencias_por_lote(lote_id, db_conn)
    assert ocorrencias[0]["tipo"] == "T"
    assert ocorrencias[0]["mensagem"] == "CPF 123 inválido"
    assert ocorrencias[1]["tipo"] is None


def test_mapa_isolado_por_lote(db_conn):
    lote_1 = repo.criar_lote("dry_run", "h1", db_conn)
    lote_2 = repo.criar_lote("dry_run", "h2", db_conn)
    db_conn.commit()
    repo.registrar_mapa(lote_1, "pessoas", "LEG-9", 100, db_conn)
    db_conn.commit()
    assert repo.resolver_id_qion("pessoas", "LEG-9", lote_1, db_conn) == 100
    assert repo.resolver_id_qion("pessoas", "LEG-9", lote_2, db_conn) is None


def test_buscar_ultimo_lote_por_hash(db_conn):
    lote_1 = repo.criar_lote("dry_run", "hashX", db_conn)
    db_conn.commit()
    repo.finalizar_lote(lote_1, "concluido", "{}", db_conn)
    db_conn.commit()
    lote_2 = repo.criar_lote("dry_run", "hashX", db_conn)
    db_conn.commit()
    repo.finalizar_lote(lote_2, "concluido", "{}", db_conn)
    db_conn.commit()

    ultimo = repo.buscar_ultimo_lote_por_hash("hashX", "dry_run", db_conn)
    assert ultimo["id"] == lote_2
    assert ultimo["status"] == "concluido"
    assert repo.buscar_ultimo_lote_por_hash("hash-inexistente", "dry_run", db_conn) is None


def test_contar_ocorrencias_por_severidade(db_conn):
    lote_id = repo.criar_lote("dry_run", "hashY", db_conn)
    db_conn.commit()
    repo.registrar_ocorrencia(lote_id, "pessoas", "erro", "erro 1", db_conn)
    repo.registrar_ocorrencia(lote_id, "pessoas", "erro", "erro 2", db_conn)
    repo.registrar_ocorrencia(lote_id, "pessoas", "aviso", "aviso 1", db_conn)
    db_conn.commit()
    assert repo.contar_ocorrencias_por_severidade(lote_id, "erro", db_conn) == 2
    assert repo.contar_ocorrencias_por_severidade(lote_id, "aviso", db_conn) == 1
    assert repo.contar_ocorrencias_por_severidade(lote_id, "info", db_conn) == 0


def test_buscar_usuarios_ativos_por_nome(db_conn):
    criar_usuario_com_papel(db_conn, "profissional", "ana@teste.com")
    criar_usuario_com_papel(db_conn, "profissional", "bruno@teste.com")
    resultado = repo.buscar_usuarios_ativos("profissional", db_conn)
    assert len(resultado) == 2


def test_buscar_usuarios_ativos_por_email(db_conn):
    criar_usuario_com_papel(db_conn, "profissional", "carla@teste.com")
    resultado = repo.buscar_usuarios_ativos("carla@teste", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["email"] == "carla@teste.com"


def test_buscar_usuarios_ativos_ignora_case_e_acento(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('José Ápice', 'jose@teste.com')")
    pessoa_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, ?, ?)",
        (pessoa_id, "jose@teste.com", "hash", "profissional"),
    )
    db_conn.commit()
    resultado = repo.buscar_usuarios_ativos("jose apice", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "José Ápice"


def test_buscar_usuarios_ativos_exclui_inativos(db_conn):
    id_ativo = criar_usuario_com_papel(db_conn, "profissional", "ativo@teste.com")
    id_inativo = criar_usuario_com_papel(db_conn, "profissional", "inativo@teste.com")
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (id_inativo,))
    db_conn.commit()
    resultado = repo.buscar_usuarios_ativos("profissional", db_conn)
    assert [u["id"] for u in resultado] == [id_ativo]


def test_buscar_usuarios_ativos_limita_a_dez_resultados(db_conn):
    for i in range(12):
        criar_usuario_com_papel(db_conn, "profissional", f"usuario{i}@teste.com")
    resultado = repo.buscar_usuarios_ativos("profissional", db_conn)
    assert len(resultado) == 10


def test_buscar_lote_por_id_encontrado(db_conn):
    lote_id = repo.criar_lote("dry_run", "hashZ", db_conn)
    db_conn.commit()
    repo.finalizar_lote(lote_id, "concluido", '{"erros": 0}', db_conn)
    db_conn.commit()

    lote = repo.buscar_lote_por_id(lote_id, db_conn)
    assert lote["id"] == lote_id
    assert lote["modo"] == "dry_run"
    assert lote["status"] == "concluido"
    assert lote["pacote_hash"] == "hashZ"
    assert lote["resumo_json"] == '{"erros": 0}'


def test_buscar_lote_por_id_inexistente(db_conn):
    assert repo.buscar_lote_por_id(999999, db_conn) is None


def test_atualizar_progresso_reflete_em_buscar_lote_por_id(db_conn):
    lote_id = repo.criar_lote("executar", "hashW", db_conn)
    db_conn.commit()

    repo.atualizar_progresso(lote_id, "pacientes", 3, 11, db_conn)
    db_conn.commit()

    lote = repo.buscar_lote_por_id(lote_id, db_conn)
    assert lote["etapa_nome"] == "pacientes"
    assert lote["etapa_indice"] == 3
    assert lote["etapa_total"] == 11
