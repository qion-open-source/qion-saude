import json

from app.services import documentos as svc_doc
from app.services import profissional as svc_prof
from app.services import servicos as svc_srv
from app.services import servicos_importacao as svc_srv_imp
from app.services import whatsapp_config as svc_wapp
from app.whatsapp import optin_manager


def _seed_usuario(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'admin@teste.com')")
    cur = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'admin@teste.com', 'x', 'administrador')"
    )
    conn.commit()
    return cur.lastrowid


def _logs(conn, entidade):
    return conn.execute("SELECT * FROM log_auditoria WHERE entidade = ? ORDER BY id", (entidade,)).fetchall()


# ── documentos ────────────────────────────────────────────────────────────────


def _seed_documento_base(conn, usuario_id):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '22222222222', 'p@p.com')")
    conn.commit()
    pessoa_id = conn.execute("SELECT id FROM pessoas WHERE cpf = '22222222222'").fetchone()["id"]
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    conn.commit()
    return pessoa_id


def test_criar_documento_gera_create(db_conn):
    usuario_id = _seed_usuario(db_conn)
    pessoa_id = _seed_documento_base(db_conn, usuario_id)
    doc_id = svc_doc.criar_documento("Título", "<p>conteúdo</p>", pessoa_id, "", usuario_id, db_conn)
    logs = _logs(db_conn, "documentos")
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE" and logs[0]["entidade_id"] == doc_id


def test_remover_documento_gera_delete_fisico_com_snapshot(db_conn):
    usuario_id = _seed_usuario(db_conn)
    pessoa_id = _seed_documento_base(db_conn, usuario_id)
    doc_id = svc_doc.criar_documento("Título", "<p>conteúdo</p>", pessoa_id, "", usuario_id, db_conn)
    svc_doc.remover(doc_id, usuario_id, db_conn, "profissional")
    logs = [log for log in _logs(db_conn, "documentos") if log["acao"] == "DELETE"]
    assert len(logs) == 1
    assert logs[0]["dados_depois"] is None
    assert logs[0]["dados_antes"] is not None


def test_criar_modelo_documento_gera_create(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc_doc.criar_modelo("Modelo X", "desc", "geral", "<p>texto</p>", usuario_id, db_conn)
    logs = _logs(db_conn, "documento_modelos")
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE"


# ── serviços ──────────────────────────────────────────────────────────────────


def test_criar_atualizar_desativar_servico_gera_registros(db_conn):
    usuario_id = _seed_usuario(db_conn)
    servico_id = svc_srv.criar("S1", "Serviço 1", db_conn, usuario_id=usuario_id)
    svc_srv.atualizar(servico_id, "S1", "Serviço 1 Editado", db_conn, usuario_id=usuario_id)
    svc_srv.definir_ativo(servico_id, False, db_conn, usuario_id=usuario_id)
    logs = _logs(db_conn, "servicos")
    assert [log["acao"] for log in logs] == ["CREATE", "UPDATE", "UPDATE"]
    assert all(log["usuario_id"] == usuario_id for log in logs)


# ── profissional ──────────────────────────────────────────────────────────────


def test_salvar_dados_profissionais_gera_create_e_update(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc_prof.salvar(usuario_id, {"ocupacao": "Psicólogo", "especialidade": "Clínica", "identidade": "CRP 123"}, db_conn)
    svc_prof.salvar(
        usuario_id, {"ocupacao": "Psicólogo", "especialidade": "Clínica Infantil", "identidade": "CRP 123"}, db_conn
    )
    logs = _logs(db_conn, "profissional")
    assert [log["acao"] for log in logs] == ["CREATE", "UPDATE"]


# ── whatsapp_config ───────────────────────────────────────────────────────────


def test_salvar_whatsapp_config_gera_create_mascarando_token(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc_wapp.salvar(
        usuario_id,
        {"wapp_phone_id": "12345", "wapp_token": "token-secreto", "wapp_webhook_secret": "segredo"},
        db_conn,
    )
    logs = _logs(db_conn, "usuario_whatsapp_config")
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE"
    depois = json.loads(logs[0]["dados_depois"])
    assert depois["wapp_token_cifrado"] == "***"
    assert depois["wapp_webhook_secret"] == "***"


# ── opt-in/opt-out WhatsApp (LGPD) ─────────────────────────────────────────────


async def _conceder(pessoa_id, numero, usuario_id, conn):
    await optin_manager.conceder_optin(pessoa_id, numero, "manual", None, conn, usuario_id=usuario_id)


def test_conceder_e_revogar_optin_geram_registros(db_conn):
    import asyncio

    usuario_id = _seed_usuario(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente Optin', '33333333333', 'o@o.com')"
    )
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf = '33333333333'").fetchone()["id"]

    asyncio.run(_conceder(pessoa_id, "5511999999999", usuario_id, db_conn))
    asyncio.run(
        optin_manager.revogar_optin(pessoa_id, "5511999999999", "pedido do paciente", db_conn, usuario_id=usuario_id)
    )

    logs = _logs(db_conn, "wapp_optin")
    assert [log["acao"] for log in logs] == ["CREATE", "UPDATE"]
    assert all(log["usuario_id"] == usuario_id for log in logs)


# ── importação CSV (origem='importacao') ──────────────────────────────────────


def test_importar_servicos_gera_create_com_origem_importacao(db_conn):
    usuario_id = _seed_usuario(db_conn)
    csv_bytes = "codigo;descricao\nS10;Serviço Importado\n".encode("utf-8-sig")
    resultado = svc_srv_imp.executar(csv_bytes, db_conn, usuario_id=usuario_id)
    assert resultado.ok
    logs = _logs(db_conn, "servicos")
    novos = [log for log in logs if log["acao"] == "CREATE"]
    assert len(novos) == 1
    assert novos[0]["origem"] == "importacao"
    assert novos[0]["usuario_id"] == usuario_id
