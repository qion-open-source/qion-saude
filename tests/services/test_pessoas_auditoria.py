from app.services import pessoas as svc
from app.services import pessoas_juridicas as svc_pj


def _seed_usuario(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    cur = conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.commit()
    return cur.lastrowid


def _logs(conn, entidade):
    return conn.execute("SELECT * FROM log_auditoria WHERE entidade = ? ORDER BY id", (entidade,)).fetchall()


_DADOS_MINIMOS = {
    "nome_completo": "Ana Beatriz",
    "data_nascimento": "1990-05-10",
    "sexo": "F",
}


def test_criar_paciente_completo_gera_create_pessoa_e_paciente(db_conn):
    usuario_id = _seed_usuario(db_conn)
    paciente_id = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn, usuario_id=usuario_id)
    logs_pessoas = _logs(db_conn, "pessoas")
    logs_pacientes = _logs(db_conn, "pacientes")
    assert len(logs_pessoas) == 1 and logs_pessoas[0]["acao"] == "CREATE"
    assert logs_pessoas[0]["usuario_id"] == usuario_id
    assert len(logs_pacientes) == 1 and logs_pacientes[0]["acao"] == "CREATE"
    assert logs_pacientes[0]["entidade_id"] == paciente_id


def test_atualizar_dados_paciente_gera_update_com_diff(db_conn):
    usuario_id = _seed_usuario(db_conn)
    paciente_id = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn, usuario_id=usuario_id)
    svc.atualizar_dados_paciente(
        paciente_id, {**_DADOS_MINIMOS, "nome_completo": "Ana Beatriz Souza"}, "obs", db_conn, usuario_id=usuario_id
    )
    logs_pessoas = [log for log in _logs(db_conn, "pessoas") if log["acao"] == "UPDATE"]
    logs_pacientes = [log for log in _logs(db_conn, "pacientes") if log["acao"] == "UPDATE"]
    assert len(logs_pessoas) == 1
    assert len(logs_pacientes) == 1


def test_desativar_paciente_gera_soft_delete(db_conn):
    usuario_id = _seed_usuario(db_conn)
    paciente_id = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn, usuario_id=usuario_id)
    svc.desativar_paciente(paciente_id, db_conn, usuario_id=usuario_id)
    logs = [log for log in _logs(db_conn, "pacientes") if log["acao"] == "SOFT_DELETE"]
    assert len(logs) == 1
    assert logs[0]["dados_depois"] is None


def test_vincular_responsavel_gera_create(db_conn):
    usuario_id = _seed_usuario(db_conn)
    paciente_id = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn, usuario_id=usuario_id)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Responsavel', '33344455566', 'r@r.com')")
    db_conn.commit()
    resp_pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf = '33344455566'").fetchone()["id"]
    svc.vincular_responsavel(paciente_id, resp_pessoa_id, "mae", db_conn, usuario_id=usuario_id)
    logs = _logs(db_conn, "paciente_responsaveis")
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE"


def test_pessoa_juridica_criar_atualizar_excluir_geram_registros(db_conn):
    usuario_id = _seed_usuario(db_conn)
    pj_id = svc_pj.criar(usuario_id, {"cnpj": "11222333000181", "nome_fantasia": "PJ Teste"}, db_conn)
    svc_pj.atualizar(pj_id, usuario_id, {"cnpj": "11222333000181", "nome_fantasia": "PJ Teste Ltda"}, db_conn)
    svc_pj.excluir(pj_id, usuario_id, db_conn)
    logs = _logs(db_conn, "pessoas_juridicas")
    acoes = [log["acao"] for log in logs]
    assert acoes == ["CREATE", "UPDATE", "SOFT_DELETE"]
    assert all(log["usuario_id"] == usuario_id for log in logs)
