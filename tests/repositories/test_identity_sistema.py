import pytest

from app.repositories import identity as repo
from app.services import identity as svc_identity


def test_primeira_chamada_cria_usuario_tecnico(db_conn):
    uid = repo.obter_usuario_sistema(db_conn)

    row = db_conn.execute(
        "SELECT u.id, u.email, u.papel, u.ativo, p.cpf, p.nome_completo "
        "FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id WHERE u.id = ?",
        (uid,),
    ).fetchone()
    assert row["email"] == "sistema@qion.local"
    assert row["papel"] == "colaborador"
    assert row["ativo"] == 0
    assert row["cpf"] == "SISTEMA-QION"
    assert row["nome_completo"] == "Sistema automático"


def test_chamada_repetida_e_idempotente(db_conn):
    uid1 = repo.obter_usuario_sistema(db_conn)
    uid2 = repo.obter_usuario_sistema(db_conn)
    assert uid1 == uid2

    n_users = db_conn.execute("SELECT COUNT(*) AS n FROM usuarios WHERE email = 'sistema@qion.local'").fetchone()["n"]
    n_pessoas = db_conn.execute("SELECT COUNT(*) AS n FROM pessoas WHERE email = 'sistema@qion.local'").fetchone()["n"]
    assert n_users == 1
    assert n_pessoas == 1


def test_usuario_tecnico_nao_autentica(db_conn):
    repo.obter_usuario_sistema(db_conn)
    with pytest.raises(ValueError, match="E-mail ou senha incorretos"):
        svc_identity.autenticar("sistema@qion.local", "qualquer-senha", db_conn)


def test_hash_gerado_nunca_e_vazio_e_tem_formato_bcrypt(db_conn):
    repo.obter_usuario_sistema(db_conn)
    senha_hash = db_conn.execute("SELECT senha_hash FROM usuarios WHERE email = 'sistema@qion.local'").fetchone()[
        "senha_hash"
    ]
    assert senha_hash.startswith("$2")
    assert len(senha_hash) >= 59


def test_provisionamento_nao_cria_segundo_administrador(db_conn):
    # não colide com uq_usuarios_administrador_unico
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Adm', '1', 'adm@t.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'adm@t.com', 'x', 'administrador')"
    )
    db_conn.commit()

    repo.obter_usuario_sistema(db_conn)  # não deve levantar IntegrityError
    admins = db_conn.execute("SELECT COUNT(*) AS n FROM usuarios WHERE papel = 'administrador'").fetchone()["n"]
    assert admins == 1
