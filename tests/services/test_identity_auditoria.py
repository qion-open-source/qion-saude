import hashlib
import json

from app.services import identity as svc_identity
from app.services import identity_usuarios as svc


def _seed_admin(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'admin@teste.com')")
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'admin@teste.com', 'x', 'administrador')"
    )
    conn.commit()
    return 1


def _seed_profissional(conn, email="prof@teste.com") -> int:
    cur = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Prof', ?)", (email,))
    pessoa_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', 'profissional')",
        (pessoa_id, email),
    )
    conn.commit()
    return cur2.lastrowid


def _logs(conn, entidade=None):
    if entidade:
        return conn.execute("SELECT * FROM log_auditoria WHERE entidade = ? ORDER BY id", (entidade,)).fetchall()
    return conn.execute("SELECT * FROM log_auditoria ORDER BY id").fetchall()


def test_desativar_gera_registro_soft_delete(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    svc.desativar(prof_id, admin_id, db_conn)
    logs = _logs(db_conn, "usuarios")
    registro = [log for log in logs if log["entidade_id"] == prof_id and log["acao"] == "SOFT_DELETE"]
    assert len(registro) == 1
    assert registro[0]["usuario_id"] == admin_id
    assert registro[0]["dados_depois"] is None
    assert json.loads(registro[0]["dados_antes"])["ativo"] == 1


def test_ativar_gera_registro_update(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    svc.desativar(prof_id, admin_id, db_conn)
    svc.ativar(prof_id, admin_id, db_conn)
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == prof_id and log["acao"] == "UPDATE"]
    assert len(logs) == 1
    assert json.loads(logs[0]["dados_depois"])["ativo"] == 1


async def test_criar_usuario_para_pessoa_gera_registro_create(db_conn):
    admin_id = _seed_admin(db_conn)
    cur = db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('X', 'x@teste.com')")
    db_conn.commit()
    pessoa_id = cur.lastrowid
    usuario_id, _senha = await svc.criar_usuario_para_pessoa(
        pessoa_id, "x@teste.com", "profissional", admin_id, db_conn
    )
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == usuario_id]
    assert len(logs) == 1
    assert logs[0]["acao"] == "CREATE"
    assert logs[0]["usuario_id"] == admin_id
    assert logs[0]["dados_antes"] is None


def test_redefinir_senha_mascara_senha_hash_no_log(db_conn):
    _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    db_conn.execute("UPDATE usuarios SET requer_troca_senha = 1 WHERE id = ?", (prof_id,))
    db_conn.commit()
    svc_identity.redefinir_senha(prof_id, "novasenha123", db_conn)
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == prof_id]
    assert len(logs) == 1
    depois = json.loads(logs[0]["dados_depois"])
    assert depois["senha_hash"] == "***"


def test_convidar_e_revogar_geram_registros(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("convidado@teste.com", "profissional", admin_id, db_conn)
    convite = db_conn.execute("SELECT id FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    svc.revogar_convite(convite["id"], admin_id, db_conn)
    logs = _logs(db_conn, "convites_usuario")
    acoes = [log["acao"] for log in logs]
    assert acoes == ["CREATE", "UPDATE"]
    depois_create = json.loads(logs[0]["dados_depois"])
    assert depois_create["token"] == "***"


def test_transferir_administrador_gera_dois_registros_update(db_conn):
    admin_id = _seed_admin(db_conn)
    alvo_id = _seed_profissional(db_conn)
    svc.transferir_administrador(admin_id, alvo_id, db_conn)
    logs = _logs(db_conn, "usuarios")
    entidade_ids = {log["entidade_id"] for log in logs if log["acao"] == "UPDATE"}
    assert entidade_ids == {admin_id, alvo_id}


def test_alterar_papel_gera_registro_update_com_antes_e_depois(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    svc.alterar_papel(prof_id, "colaborador", admin_id, db_conn)
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == prof_id]
    assert len(logs) == 1
    assert logs[0]["acao"] == "UPDATE"
    assert logs[0]["usuario_id"] == admin_id
    assert json.loads(logs[0]["dados_antes"])["papel"] == "profissional"
    assert json.loads(logs[0]["dados_depois"])["papel"] == "colaborador"


def test_registrar_primeiro_usuario_gera_registro_create_sem_ator(db_conn):
    usuario_id = svc_identity.registrar_primeiro_usuario(
        cpf="52998224725",
        nome_completo="Fulano",
        email="fulano@teste.com",
        telefone="11999999999",
        senha="senha1234",
        codigo_primeiro_acesso="ABCD-EFGH-JKMN-P234",
        hash_configurado=hashlib.sha256(b"ABCDEFGHJKMNP234").hexdigest(),
        conn=db_conn,
    )
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == usuario_id]
    assert len(logs) == 1
    assert logs[0]["acao"] == "CREATE"
    assert logs[0]["usuario_id"] is None


def test_alterar_senha_gera_registro_update_mascarado(db_conn):
    admin_id = _seed_admin(db_conn)
    from tests.conftest import senha_hash_teste

    db_conn.execute(
        "UPDATE usuarios SET senha_hash = ? WHERE id = ?",
        (senha_hash_teste("senhaatual1"), admin_id),
    )
    db_conn.commit()
    svc_identity.alterar_senha(admin_id, "senhaatual1", "senhanova1", db_conn)
    logs = [log for log in _logs(db_conn, "usuarios") if log["entidade_id"] == admin_id]
    assert len(logs) == 1
    depois = json.loads(logs[0]["dados_depois"])
    assert depois["senha_hash"] == "***"


def test_rollback_de_transacao_nao_deixa_registro_orfao(db_conn):
    # Reproduz o contrato de D6: auditoria.registrar() é gravado na mesma
    # transação da operação de negócio — se algo após o registro falhar e a
    # transação for revertida, o registro de auditoria não deve sobreviver.
    from app.services import auditoria

    admin_id = _seed_admin(db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    try:
        auditoria.registrar(db_conn, admin_id, "CREATE", "pacientes", 999, depois={"a": 1})
        assert db_conn.execute("SELECT COUNT(*) FROM log_auditoria").fetchone()[0] == 1
        raise RuntimeError("falha simulada após o registro de auditoria")
    except RuntimeError:
        db_conn.rollback()
    assert db_conn.execute("SELECT COUNT(*) FROM log_auditoria").fetchone()[0] == 0
