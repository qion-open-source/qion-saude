import pytest

from app.services import identity_usuarios as svc
from tests.conftest import criar_usuario_com_papel


def _usuarios(conn) -> tuple[int, int]:
    admin_id = criar_usuario_com_papel(conn, "administrador", "admin@teste.com")
    alvo_id = criar_usuario_com_papel(conn, "colaborador", "alvo@teste.com")
    return admin_id, alvo_id


def _empresa(conn, usuario_id: int, cnpj: str, ativo: int = 1) -> int:
    cur = conn.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia, ativo) VALUES (?, ?, 'Clínica', ?)",
        (usuario_id, cnpj, ativo),
    )
    conn.commit()
    return cur.lastrowid


def _empresa_ativa(conn, usuario_id: int, pj_id: int | None) -> None:
    conn.execute("UPDATE usuarios SET pj_ativa_id = ? WHERE id = ?", (pj_id, usuario_id))
    conn.commit()


def _email(conn, usuario_id: int) -> None:
    conn.execute(
        "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
        "VALUES (?, 'brevo', 'x', 'clinica@teste.com')",
        (usuario_id,),
    )
    conn.commit()


def _whatsapp(conn, usuario_id: int, phone_id: str) -> None:
    conn.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id) VALUES (?, ?)", (usuario_id, phone_id)
    )
    conn.commit()


def _credencial(conn, usuario_id: int, titular_tipo: str, pj_id: int | None, ativo: int = 1) -> int:
    empresa_id = conn.execute("INSERT INTO pagamento_empresas (nome, provedor) VALUES ('Asaas', 'asaas')").lastrowid
    cur = conn.execute(
        "INSERT INTO pagamento_credenciais (empresa_id, usuario_id, titular_tipo, pessoa_juridica_id, "
        "api_key_cifrada, webhook_id_publico, ativo) VALUES (?, ?, ?, ?, 'x', ?, ?)",
        (empresa_id, usuario_id, titular_tipo, pj_id, f"wh-{usuario_id}-{titular_tipo}-{empresa_id}", ativo),
    )
    conn.commit()
    return cur.lastrowid


def _dono_das_empresas(conn) -> set[int]:
    return {row["usuario_id"] for row in conn.execute("SELECT usuario_id FROM pessoas_juridicas")}


def _pj_ativa(conn, usuario_id: int) -> int | None:
    return conn.execute("SELECT pj_ativa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()["pj_ativa_id"]


def _papel(conn, usuario_id: int) -> str:
    return conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()["papel"]


def test_leva_as_empresas_e_a_empresa_ativa(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    pj_ativa = _empresa(db_conn, admin_id, "11222333000181")
    _empresa(db_conn, admin_id, "11444777000161", ativo=0)
    _empresa_ativa(db_conn, admin_id, pj_ativa)

    svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert _dono_das_empresas(db_conn) == {alvo_id}
    assert _pj_ativa(db_conn, alvo_id) == pj_ativa
    assert _pj_ativa(db_conn, admin_id) is None


def test_leva_a_configuracao_de_email(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    _email(db_conn, admin_id)

    svc.transferir_administrador(admin_id, alvo_id, db_conn)

    donos = [row["usuario_id"] for row in db_conn.execute("SELECT usuario_id FROM usuario_email_config")]
    assert donos == [alvo_id]


def test_leva_so_as_credenciais_de_empresa(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    pj_id = _empresa(db_conn, admin_id, "11222333000181")
    credencial_pj = _credencial(db_conn, admin_id, "pj", pj_id)
    credencial_pj_inativa = _credencial(db_conn, admin_id, "pj", pj_id, ativo=0)
    credencial_pf = _credencial(db_conn, admin_id, "pf", None)

    svc.transferir_administrador(admin_id, alvo_id, db_conn)

    donos = {
        row["id"]: row["usuario_id"] for row in db_conn.execute("SELECT id, usuario_id FROM pagamento_credenciais")
    }
    assert donos == {credencial_pj: alvo_id, credencial_pj_inativa: alvo_id, credencial_pf: admin_id}


def test_registra_na_auditoria_a_troca_de_dono(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    pj_id = _empresa(db_conn, admin_id, "11222333000181")
    _email(db_conn, admin_id)
    _credencial(db_conn, admin_id, "pj", pj_id)
    _whatsapp(db_conn, admin_id, "111")

    svc.transferir_administrador(admin_id, alvo_id, db_conn)

    entidades = {
        row["entidade"]
        for row in db_conn.execute(
            "SELECT entidade FROM log_auditoria WHERE acao = 'UPDATE' AND usuario_id = ?", (admin_id,)
        )
    }
    esperadas = {"pessoas_juridicas", "usuario_email_config", "pagamento_credenciais", "usuario_whatsapp_config"}
    assert esperadas <= entidades


def test_sem_empresa_no_anterior_mantem_a_empresa_ativa_do_destino(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    pj_do_alvo = _empresa(db_conn, alvo_id, "11222333000181")
    _empresa_ativa(db_conn, alvo_id, pj_do_alvo)

    svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert _pj_ativa(db_conn, alvo_id) == pj_do_alvo


def test_destino_com_email_proprio_recusa_sem_mudar_nada(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    _email(db_conn, admin_id)
    _email(db_conn, alvo_id)

    with pytest.raises(ValueError, match="já tem configuração de e-mail"):
        svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert (_papel(db_conn, admin_id), _papel(db_conn, alvo_id)) == ("administrador", "colaborador")


def test_destino_com_credencial_de_empresa_ativa_recusa_sem_mudar_nada(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    _credencial(db_conn, admin_id, "pj", _empresa(db_conn, admin_id, "11222333000181"))
    _credencial(db_conn, alvo_id, "pj", _empresa(db_conn, alvo_id, "11444777000161"))

    with pytest.raises(ValueError, match="já tem credencial de pagamento de empresa ativa"):
        svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert (_papel(db_conn, admin_id), _papel(db_conn, alvo_id)) == ("administrador", "colaborador")
    assert {row["usuario_id"] for row in db_conn.execute("SELECT usuario_id FROM pessoas_juridicas")} == {
        admin_id,
        alvo_id,
    }


def test_destino_com_whatsapp_proprio_recusa_sem_mudar_nada(db_conn):
    admin_id, alvo_id = _usuarios(db_conn)
    _whatsapp(db_conn, admin_id, "111")
    _whatsapp(db_conn, alvo_id, "222")

    with pytest.raises(ValueError, match="já tem configuração de WhatsApp"):
        svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert (_papel(db_conn, admin_id), _papel(db_conn, alvo_id)) == ("administrador", "colaborador")


# Item 19.176: com mais de um conflito, a mensagem junta o último com "e".
@pytest.mark.parametrize(
    ("com_credencial", "lista"),
    [
        (False, "configuração de WhatsApp e configuração de e-mail"),
        (
            True,
            "configuração de WhatsApp, configuração de e-mail e credencial de pagamento de empresa ativa",
        ),
    ],
    ids=["dois", "tres"],
)
def test_destino_com_varios_conflitos_lista_todos_com_e_no_ultimo(db_conn, com_credencial, lista):
    admin_id, alvo_id = _usuarios(db_conn)
    for usuario_id, phone_id, cnpj in ((admin_id, "111", "11222333000181"), (alvo_id, "222", "11444777000161")):
        _whatsapp(db_conn, usuario_id, phone_id)
        _email(db_conn, usuario_id)
        if com_credencial:
            _credencial(db_conn, usuario_id, "pj", _empresa(db_conn, usuario_id, cnpj))

    with pytest.raises(ValueError) as erro:
        svc.transferir_administrador(admin_id, alvo_id, db_conn)

    assert f"já tem {lista}. " in str(erro.value)
    assert (_papel(db_conn, admin_id), _papel(db_conn, alvo_id)) == ("administrador", "colaborador")
