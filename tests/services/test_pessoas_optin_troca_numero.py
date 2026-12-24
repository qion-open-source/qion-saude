from app.repositories import mensageria as repo_msg
from app.services import pessoas as svc

_DADOS = {"nome_completo": "Ana Beatriz", "data_nascimento": "1990-05-10", "sexo": "F"}


def _optin(conn, pessoa_id, numero):
    status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    return (status["optin"], status["origem"]) if status else None


def _revogado(conn, pessoa_id, numero):
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 0, 'manual')",
        (pessoa_id, numero),
    )
    conn.commit()


def _pessoa_do_paciente(conn, paciente_id):
    return conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]


def test_trocar_o_telefone_da_pessoa_registra_o_consentimento_do_numero_novo(db_conn):
    pid = svc.criar_pessoa_standalone({**_DADOS, "telefone": "11900001111"}, db_conn)
    svc.atualizar_pessoa_standalone(pid, {**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _optin(db_conn, pid, "+5511988887777") == (1, "sistema")


def test_trocar_o_telefone_do_paciente_registra_o_consentimento_do_numero_novo(db_conn):
    paciente_id = svc.criar_paciente_completo({**_DADOS, "telefone": "11900001111"}, None, db_conn)
    svc.atualizar_dados_paciente(paciente_id, {**_DADOS, "telefone": "11988887777"}, None, db_conn)
    assert _optin(db_conn, _pessoa_do_paciente(db_conn, paciente_id), "+5511988887777") == (1, "sistema")


def test_incluir_telefone_na_pessoa_sem_telefone_registra_o_consentimento(db_conn):
    pid = svc.criar_pessoa_standalone(dict(_DADOS), db_conn)
    svc.atualizar_pessoa_standalone(pid, {**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _optin(db_conn, pid, "+5511988887777") == (1, "sistema")


def test_editar_sem_trocar_o_numero_nao_desfaz_a_revogacao(db_conn):
    pid = svc.criar_pessoa_standalone(dict(_DADOS), db_conn)
    db_conn.execute("UPDATE pessoas SET telefone = '+5511988887777' WHERE id = ?", (pid,))
    _revogado(db_conn, pid, "+5511988887777")
    svc.atualizar_pessoa_standalone(pid, {**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _optin(db_conn, pid, "+5511988887777") == (0, "manual")


def test_voltar_para_um_numero_revogado_mantem_a_revogacao(db_conn):
    pid = svc.criar_pessoa_standalone({**_DADOS, "telefone": "11900001111"}, db_conn)
    _revogado(db_conn, pid, "+5511988887777")
    svc.atualizar_pessoa_standalone(pid, {**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _optin(db_conn, pid, "+5511988887777") == (0, "manual")
