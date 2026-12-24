import json

import bcrypt
import httpx
import pytest
from cryptography.fernet import Fernet

from app.repositories import identity as repo
from app.services import email_config
from app.services import identity_usuarios as svc
from app.services.email import brevo as email_brevo
from app.settings import settings
from tests.conftest import consentir_whatsapp
from tests.services.concorrencia import outro_pedido_na_leitura


def _configurar_email_ativo(conn, monkeypatch, admin_id, api_key="xkeysib-fake-1"):
    # T1/T5: nenhum teste toca rede — o cliente httpx do BrevoEmailGateway é
    # trocado por um MockTransport antes de qualquer envio real ser tentado.
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"messageId": "msg_test"})

    mock_client = httpx.AsyncClient(base_url="https://api.brevo.com", transport=httpx.MockTransport(_handler))
    monkeypatch.setattr(email_brevo, "_get_client", lambda: mock_client)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    email_config.salvar(admin_id, {"api_key": api_key, "remetente_email": "no-reply@qion.example"}, conn)


def _seed_template_nova_senha(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-nova-senha', 'tpl_nova_senha', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, sua senha e {{2}}"}]', 'enviar_nova_senha')
        """
    )
    conn.commit()


def _seed_template_codigo_nova_senha(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-cod-nova-senha', 'tpl_cod_nova_senha', 'pt_BR', 'AUTHENTICATION', 'APPROVED',
                '[{"type": "BODY", "text": "Seu codigo e {{1}}"},
                  {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Copiar codigo",
                   "url": "https://q.example/{{1}}"}]}]', 'enviar_nova_senha')
        """
    )
    conn.commit()


def _seed_template_convite(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-convite', 'tpl_convite', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, voce foi convidado"}]', 'enviar_convite')
        """
    )
    conn.commit()


_COMPONENTES_CONVITE_COM_BOTAO = json.dumps(
    [
        {"type": "BODY", "text": "Ola {{1}}, voce foi convidado"},
        {
            "type": "BUTTONS",
            "buttons": [
                {"type": "URL", "text": "Aceitar convite", "url": "https://q.example/identity/aceitar-convite/{{1}}"}
            ],
        },
    ]
)


def _seed_template_convite_com_botao(conn):
    conn.execute(
        "INSERT INTO wapp_templates "
        "(template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('tpl-convite-btn', 'tpl_convite_btn', 'pt_BR', 'UTILITY', 'APPROVED', ?, 'enviar_convite')",
        (_COMPONENTES_CONVITE_COM_BOTAO,),
    )
    conn.commit()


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


# ── convidar ──────────────────────────────────────────────────────────────────


def test_convidar_gera_token_e_convite_pendente(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("novo@teste.com", "profissional", admin_id, db_conn)
    assert token
    convites = svc.listar_convites_pendentes(db_conn)
    assert len(convites) == 1
    assert convites[0]["email"] == "novo@teste.com"
    assert convites[0]["papel"] == "profissional"


def test_convidar_papel_invalido_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="Papel"):
        svc.convidar("novo@teste.com", "administrador", admin_id, db_conn)


def test_convidar_email_ja_cadastrado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="xiste"):
        svc.convidar("admin@teste.com", "profissional", admin_id, db_conn)


def test_convidar_email_malformado_rejeita(db_conn):
    # S-01: validação de e-mail agora usa o mesmo regex de PerfilUpdate/PessoaCreate —
    # "a@@b" tinha "@" e passava na checagem antiga (`"@" not in email`).
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="E-mail inválido"):
        svc.convidar("a@@b", "profissional", admin_id, db_conn)


def test_convidar_com_telefone_valido_grava_normalizado(db_conn):
    admin_id = _seed_admin(db_conn)
    svc.convidar("comtel@teste.com", "profissional", admin_id, db_conn, telefone="11999998888")
    convites = svc.listar_convites_pendentes(db_conn)
    assert convites[0]["telefone"] == "+5511999998888"


def test_convidar_sem_telefone_grava_null(db_conn):
    admin_id = _seed_admin(db_conn)
    svc.convidar("semtel@teste.com", "profissional", admin_id, db_conn)
    convites = svc.listar_convites_pendentes(db_conn)
    assert convites[0]["telefone"] is None


def test_convidar_com_telefone_invalido_rejeita_e_nao_grava(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="elefone"):
        svc.convidar("telinvalido@teste.com", "profissional", admin_id, db_conn, telefone="123")
    assert svc.listar_convites_pendentes(db_conn) == []


# ── aceitar_convite ─────────────────────────────────────────────────────────


def test_aceitar_convite_cria_usuario_com_papel_do_convite(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("novo@teste.com", "colaborador", admin_id, db_conn)
    usuario_id = svc.aceitar_convite(token, "52998224725", "Novo Usuario", "11999999999", "senha1234", db_conn)
    row = db_conn.execute("SELECT papel, email FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    assert row["papel"] == "colaborador"
    assert row["email"] == "novo@teste.com"
    convite = db_conn.execute(
        "SELECT usado_em, usuario_criado_id FROM convites_usuario WHERE token = ?", (token,)
    ).fetchone()
    assert convite["usado_em"] is not None
    assert convite["usuario_criado_id"] == usuario_id


def test_aceitar_convite_token_invalido_rejeita(db_conn):
    with pytest.raises(ValueError, match="lido"):
        svc.aceitar_convite("token-inexistente", "52998224725", "X", "11999999999", "senha1234", db_conn)


def test_aceitar_convite_usado_duas_vezes_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("novo2@teste.com", "profissional", admin_id, db_conn)
    svc.aceitar_convite(token, "52998224725", "Novo", "11999999999", "senha1234", db_conn)
    with pytest.raises(ValueError, match="utilizado"):
        svc.aceitar_convite(token, "11144477735", "Outro", "11988888888", "senha5678", db_conn)


def test_aceitar_convite_revogado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("novo3@teste.com", "profissional", admin_id, db_conn)
    convite = db_conn.execute("SELECT id FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    svc.revogar_convite(convite["id"], admin_id, db_conn)
    with pytest.raises(ValueError, match="revogado"):
        svc.aceitar_convite(token, "52998224725", "Novo", "11999999999", "senha1234", db_conn)


def test_aceitar_convite_expirado_rejeita(db_conn):
    # T-01: regressão que invertesse a comparação de datas (ou quebrasse o parsing
    # de timezone de expira_em) faria convites expirados continuarem aceitáveis.
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("expirado@teste.com", "profissional", admin_id, db_conn)
    db_conn.execute("UPDATE convites_usuario SET expira_em = '2000-01-01T00:00:00+00:00' WHERE token = ?", (token,))
    db_conn.commit()
    with pytest.raises(ValueError, match="expirou"):
        svc.aceitar_convite(token, "52998224725", "Novo", "11999999999", "senha1234", db_conn)


def test_convidar_para_email_com_convite_expirado_permite_novo(db_conn):
    admin_id = _seed_admin(db_conn)
    token_antigo = svc.convidar("reconvite@teste.com", "profissional", admin_id, db_conn)
    db_conn.execute(
        "UPDATE convites_usuario SET expira_em = '2000-01-01T00:00:00+00:00' WHERE token = ?", (token_antigo,)
    )
    db_conn.commit()
    token_novo = svc.convidar("reconvite@teste.com", "profissional", admin_id, db_conn)
    assert token_novo != token_antigo


def test_aceitar_convite_cpf_ja_cadastrado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11144477735', 'paciente@teste.com')"
    )
    db_conn.commit()
    token = svc.convidar("novo4@teste.com", "profissional", admin_id, db_conn)
    with pytest.raises(ValueError, match="CPF"):
        svc.aceitar_convite(token, "11144477735", "Novo", "11999999999", "senha1234", db_conn)
    convite = db_conn.execute("SELECT usado_em FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    assert convite["usado_em"] is None


def test_aceitar_convite_email_ja_cadastrado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("corrida@teste.com", "profissional", admin_id, db_conn)
    _seed_profissional(db_conn, "corrida@teste.com")
    with pytest.raises(ValueError, match="e-mail"):
        svc.aceitar_convite(token, "52998224725", "Novo", "11999999999", "senha1234", db_conn)
    convite = db_conn.execute("SELECT usado_em FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    assert convite["usado_em"] is None


# ── ativar / desativar ───────────────────────────────────────────────────────


def test_desativar_administrador_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    outro_id = _seed_profissional(db_conn)
    with pytest.raises(ValueError, match="transferir"):
        svc.desativar(admin_id, outro_id, db_conn)


def test_desativar_a_propria_conta_rejeita(db_conn):
    _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    with pytest.raises(ValueError, match="própria conta"):
        svc.desativar(prof_id, prof_id, db_conn)


def test_desativar_e_ativar_usuario_normal(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    svc.desativar(prof_id, admin_id, db_conn)
    row = db_conn.execute("SELECT ativo FROM usuarios WHERE id = ?", (prof_id,)).fetchone()
    assert row["ativo"] == 0
    svc.ativar(prof_id, admin_id, db_conn)
    row = db_conn.execute("SELECT ativo FROM usuarios WHERE id = ?", (prof_id,)).fetchone()
    assert row["ativo"] == 1


# ── transferir_administrador ─────────────────────────────────────────────────


def test_transferir_administrador_troca_papeis_atomicamente(db_conn):
    admin_id = _seed_admin(db_conn)
    alvo_id = _seed_profissional(db_conn)
    svc.transferir_administrador(admin_id, alvo_id, db_conn)
    atual = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (admin_id,)).fetchone()
    alvo = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (alvo_id,)).fetchone()
    assert atual["papel"] == "colaborador"
    assert alvo["papel"] == "administrador"


def test_transferir_administrador_ator_nao_administrador_rejeita(db_conn):
    _seed_admin(db_conn)
    prof1_id = _seed_profissional(db_conn, "p1@teste.com")
    prof2_id = _seed_profissional(db_conn, "p2@teste.com")
    with pytest.raises(ValueError, match="Apenas o administrador"):
        svc.transferir_administrador(prof1_id, prof2_id, db_conn)


def test_transferir_administrador_para_si_mesmo_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="diferente"):
        svc.transferir_administrador(admin_id, admin_id, db_conn)


def test_transferir_administrador_alvo_inativo_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    alvo_id = _seed_profissional(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (alvo_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="inativo"):
        svc.transferir_administrador(admin_id, alvo_id, db_conn)


# ── alterar_papel ────────────────────────────────────────────────────────────


def _papel(conn, usuario_id) -> str:
    return conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()["papel"]


def test_alterar_papel_de_profissional_para_colaborador(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    svc.alterar_papel(prof_id, "colaborador", admin_id, db_conn)
    assert _papel(db_conn, prof_id) == "colaborador"


def test_alterar_papel_de_colaborador_para_profissional(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    db_conn.execute("UPDATE usuarios SET papel = 'colaborador' WHERE id = ?", (prof_id,))
    db_conn.commit()
    svc.alterar_papel(prof_id, "profissional", admin_id, db_conn)
    assert _papel(db_conn, prof_id) == "profissional"


def test_alterar_papel_ator_nao_administrador_rejeita(db_conn):
    _seed_admin(db_conn)
    colab_id = _seed_profissional(db_conn, "colab@teste.com")
    db_conn.execute("UPDATE usuarios SET papel = 'colaborador' WHERE id = ?", (colab_id,))
    db_conn.commit()
    prof_id = _seed_profissional(db_conn, "p1@teste.com")
    with pytest.raises(ValueError, match="Apenas o administrador"):
        svc.alterar_papel(prof_id, "colaborador", colab_id, db_conn)
    assert _papel(db_conn, prof_id) == "profissional"


def test_alterar_papel_alvo_administrador_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="transferência"):
        svc.alterar_papel(admin_id, "colaborador", admin_id, db_conn)
    assert _papel(db_conn, admin_id) == "administrador"


def test_alterar_papel_para_administrador_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    with pytest.raises(ValueError, match="Papel inválido"):
        svc.alterar_papel(prof_id, "administrador", admin_id, db_conn)
    assert _papel(db_conn, prof_id) == "profissional"


def test_alterar_papel_mesmo_papel_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    with pytest.raises(ValueError, match="já tem esse papel"):
        svc.alterar_papel(prof_id, "profissional", admin_id, db_conn)


def test_alterar_papel_alvo_inativo_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (prof_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="inativo"):
        svc.alterar_papel(prof_id, "colaborador", admin_id, db_conn)
    assert _papel(db_conn, prof_id) == "profissional"


def test_alterar_papel_alvo_inexistente_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.alterar_papel(9999, "colaborador", admin_id, db_conn)


# ── criar_usuario_para_pessoa ────────────────────────────────────────────────


def _seed_pessoa_sem_usuario(conn, email="pessoa@teste.com") -> int:
    cur = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Pessoa Sem Usuario', ?)", (email,))
    conn.commit()
    return cur.lastrowid


async def test_criar_usuario_para_pessoa_sucesso(db_conn):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    usuario_id, senha = await svc.criar_usuario_para_pessoa(
        pessoa_id, "pessoa@teste.com", "profissional", admin_id, db_conn
    )
    row = db_conn.execute(
        "SELECT pessoa_id, papel, requer_troca_senha, senha_hash FROM usuarios WHERE id = ?", (usuario_id,)
    ).fetchone()
    assert row["pessoa_id"] == pessoa_id
    assert row["papel"] == "profissional"
    assert row["requer_troca_senha"] == 1
    # Sem senha real: grava um hash inutilizável e não devolve senha nenhuma.
    assert senha == ""
    assert not bcrypt.checkpw(b"qualquer-senha", row["senha_hash"].encode())


async def test_criar_usuario_para_pessoa_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    sql = "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'corrida@teste.com', 'x')"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_pessoa_id", db_conn, sql, (pessoa_id,))
    erro = None
    try:
        await svc.criar_usuario_para_pessoa(pessoa_id, "pessoa@teste.com", "profissional", admin_id, db_conn)
    except ValueError as e:
        erro = str(e)

    assert erro == "Esta pessoa já é um usuário do sistema."
    assert db_conn.execute("SELECT COUNT(*) FROM usuarios WHERE pessoa_id = ?", (pessoa_id,)).fetchone()[0] == 1


async def test_criar_usuario_para_pessoa_papel_invalido_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    with pytest.raises(ValueError, match="Papel"):
        await svc.criar_usuario_para_pessoa(pessoa_id, "pessoa@teste.com", "administrador", admin_id, db_conn)


async def test_criar_usuario_para_pessoa_email_malformado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    with pytest.raises(ValueError, match="E-mail inválido"):
        await svc.criar_usuario_para_pessoa(pessoa_id, "usuario@", "profissional", admin_id, db_conn)


async def test_criar_usuario_para_pessoa_email_duplicado_pre_checagem_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn, "outra@teste.com")
    with pytest.raises(ValueError, match="xiste"):
        await svc.criar_usuario_para_pessoa(pessoa_id, "admin@teste.com", "profissional", admin_id, db_conn)


async def test_criar_usuario_para_pessoa_email_duplicado_integrity_error_rejeita(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    monkeypatch.setattr(repo, "buscar_usuario_por_email", lambda email, conn: None)
    with pytest.raises(ValueError, match="xiste"):
        await svc.criar_usuario_para_pessoa(pessoa_id, "admin@teste.com", "profissional", admin_id, db_conn)


async def test_criar_usuario_para_pessoa_pessoa_ja_usuario_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (admin_id,)).fetchone()["pessoa_id"]
    with pytest.raises(ValueError, match="já é um usuário"):
        await svc.criar_usuario_para_pessoa(pessoa_id, "outro@teste.com", "profissional", admin_id, db_conn)


async def test_criar_usuario_para_pessoa_com_telefone_e_template_enfileira_codigo(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_codigo_nova_senha(db_conn)
    cur = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, email, telefone) "
        "VALUES ('Pessoa Com Telefone', 'comtel@teste.com', '+5511999998888')"
    )
    pessoa_id = cur.lastrowid
    consentir_whatsapp(db_conn)

    usuario_id, _ = await svc.criar_usuario_para_pessoa(
        pessoa_id, "comtel@teste.com", "profissional", admin_id, db_conn
    )

    row = db_conn.execute("SELECT tipo, template_nome, finalidade, template_params FROM mensagem_fila").fetchone()
    assert row["tipo"] == "template"
    assert row["template_nome"] == "tpl_cod_nova_senha"
    assert row["finalidade"] == "enviar_nova_senha"
    params = json.loads(row["template_params"])
    body = next(c for c in params["componentes"] if c["type"] == "body")
    assert len(body["parameters"]) == 1
    assert body["parameters"][0]["text"].isdigit()
    # a tentativa de verificação foi persistida para o usuário recém-criado
    cod = db_conn.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (usuario_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


async def test_criar_usuario_para_pessoa_sem_telefone_sem_email_configurado_nao_enfileira_nada(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_nova_senha(db_conn)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)
    await svc.criar_usuario_para_pessoa(pessoa_id, "pessoa@teste.com", "profissional", admin_id, db_conn)
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 0


async def test_criar_usuario_para_pessoa_sem_telefone_com_email_configurado_cai_para_email(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    _configurar_email_ativo(db_conn, monkeypatch, admin_id)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)

    usuario_id, _ = await svc.criar_usuario_para_pessoa(
        pessoa_id, "pessoa@teste.com", "profissional", admin_id, db_conn
    )

    total_msg = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total_msg == 0
    cod = db_conn.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (usuario_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


async def test_criar_usuario_para_pessoa_devolve_canal_whatsapp(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_codigo_nova_senha(db_conn)
    cur = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, email, telefone) "
        "VALUES ('Pessoa Canal', 'canal@teste.com', '+5511999998877')"
    )
    consentir_whatsapp(db_conn)

    _usuario_id, canal = await svc.criar_usuario_para_pessoa(
        cur.lastrowid, "canal@teste.com", "profissional", admin_id, db_conn
    )

    assert canal == "whatsapp"


async def test_criar_usuario_para_pessoa_devolve_canal_email(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    _configurar_email_ativo(db_conn, monkeypatch, admin_id)
    pessoa_id = _seed_pessoa_sem_usuario(db_conn)

    _usuario_id, canal = await svc.criar_usuario_para_pessoa(
        pessoa_id, "pessoa@teste.com", "profissional", admin_id, db_conn
    )

    assert canal == "email"


# ── enviar_codigo_verificacao_admin ──────────────────────────────────────────


async def test_enviar_codigo_verificacao_admin_sucesso_enfileira_e_persiste_codigo(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_codigo_nova_senha(db_conn)
    prof_id = _prof_com_telefone(db_conn)

    canal = await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)

    assert canal == "whatsapp"
    row = db_conn.execute(
        "SELECT tipo, finalidade, template_params FROM mensagem_fila WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert row["tipo"] == "template"
    assert row["finalidade"] == "enviar_nova_senha"
    params = json.loads(row["template_params"])
    body = next(c for c in params["componentes"] if c["type"] == "body")
    assert len(body["parameters"]) == 1
    assert body["parameters"][0]["text"].isdigit()
    cod = db_conn.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


async def test_enviar_codigo_verificacao_admin_administrador_rejeita(db_conn):
    # RT-01: enviar código de verificação para o administrador por esta via permitiria que um
    # colaborador sequestrasse a conta do administrador — bloqueado independente do ator.
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="administrador"):
        await svc.enviar_codigo_verificacao_admin(admin_id, admin_id, db_conn)


async def test_enviar_codigo_verificacao_admin_usuario_inativo_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (prof_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="inativo"):
        await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)


async def test_enviar_codigo_verificacao_admin_usuario_inexistente_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="encontrado"):
        await svc.enviar_codigo_verificacao_admin(999, admin_id, db_conn)


async def test_enviar_codigo_verificacao_admin_sem_telefone_sem_email_configurado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_codigo_nova_senha(db_conn)
    prof_id = _seed_profissional(db_conn)
    with pytest.raises(ValueError, match="[Nn]enhum canal"):
        await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)
    total_msg = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    total_cod = db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"]
    assert total_msg == 0
    assert total_cod == 0


async def test_enviar_codigo_verificacao_admin_sem_telefone_com_email_configurado_cai_para_email(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    _configurar_email_ativo(db_conn, monkeypatch, admin_id)
    _seed_template_codigo_nova_senha(db_conn)
    prof_id = _seed_profissional(db_conn)

    await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)

    total_msg = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total_msg == 0
    cod = db_conn.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


async def test_enviar_codigo_verificacao_admin_sem_template_sem_email_configurado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    prof_id = _prof_com_telefone(db_conn, email="semtplcodigo@teste.com")
    with pytest.raises(ValueError, match="[Nn]enhum canal"):
        await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)
    total_msg = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    total_cod = db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"]
    assert total_msg == 0
    assert total_cod == 0


async def test_enviar_codigo_verificacao_admin_sem_template_com_email_configurado_cai_para_email(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    _configurar_email_ativo(db_conn, monkeypatch, admin_id)
    prof_id = _prof_com_telefone(db_conn, email="semtplcodigo@teste.com")

    await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)

    total_msg = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total_msg == 0
    cod = db_conn.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


# ── enviar_convite_whatsapp ──────────────────────────────────────────────────


def _criar_convite_id(conn, admin_id, email="conviteenv@teste.com", telefone="11999996666") -> int:
    token = svc.convidar(email, "profissional", admin_id, conn, telefone=telefone)
    return conn.execute("SELECT id FROM convites_usuario WHERE token = ?", (token,)).fetchone()["id"]


def test_enviar_convite_whatsapp_sucesso_enfileira_com_email_como_variavel(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)

    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)

    row = db_conn.execute(
        "SELECT tipo, template_nome, finalidade, numero_destino, pessoa_id, template_params FROM mensagem_fila"
    ).fetchone()
    assert row["tipo"] == "template"
    assert row["template_nome"] == "tpl_convite"
    assert row["finalidade"] == "enviar_convite"
    assert row["numero_destino"] == "+5511999996666"
    assert row["pessoa_id"] is None
    params = json.loads(row["template_params"])
    body = next(c for c in params["componentes"] if c["type"] == "body")
    assert body["parameters"][0]["text"] == "conviteenv@teste.com"


def test_enviar_convite_whatsapp_grava_na_fila_com_commit(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="commitenv@teste.com")

    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)

    assert not db_conn.in_transaction
    db_conn.rollback()
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila WHERE finalidade = 'enviar_convite'").fetchone()[
        "n"
    ]
    assert total == 1


def test_enviar_convite_whatsapp_registra_auditoria(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="auditenv@teste.com")

    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)

    msg_id = db_conn.execute("SELECT id FROM mensagem_fila WHERE finalidade = 'enviar_convite'").fetchone()["id"]
    log = db_conn.execute(
        "SELECT usuario_id, dados_depois FROM log_auditoria "
        "WHERE entidade = 'convites_usuario' AND entidade_id = ? AND acao = 'UPDATE'",
        (convite_id,),
    ).fetchone()
    assert log is not None
    assert log["usuario_id"] == admin_id
    assert json.loads(log["dados_depois"]) == {"envio_whatsapp": "enviar_convite", "mensagem_fila_id": msg_id}


def test_enviar_convite_whatsapp_sem_template_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    with pytest.raises(ValueError, match="modelo"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 0


def test_enviar_convite_whatsapp_sem_telefone_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="semtel2@teste.com", telefone=None)
    with pytest.raises(ValueError, match="telefone"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 0


def test_enviar_convite_whatsapp_convite_inexistente_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    with pytest.raises(ValueError, match="encontrado"):
        svc.enviar_convite_whatsapp(999, admin_id, db_conn)


def test_enviar_convite_whatsapp_convite_usado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    token = svc.convidar("usadoenv@teste.com", "profissional", admin_id, db_conn, telefone="11999995555")
    convite_id = db_conn.execute("SELECT id FROM convites_usuario WHERE token = ?", (token,)).fetchone()["id"]
    svc.aceitar_convite(token, "52998224725", "Novo", "11988887777", "senha1234", db_conn)
    with pytest.raises(ValueError, match="utilizado"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)


def test_enviar_convite_whatsapp_convite_revogado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="revogadoenv@teste.com")
    svc.revogar_convite(convite_id, admin_id, db_conn)
    with pytest.raises(ValueError, match="revogado"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)


def test_enviar_convite_whatsapp_convite_expirado_rejeita(db_conn):
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="expiradoenv@teste.com")
    db_conn.execute("UPDATE convites_usuario SET expira_em = '2000-01-01T00:00:00+00:00' WHERE id = ?", (convite_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="expirou"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)


def test_enviar_convite_whatsapp_sem_trava_permite_reenvio(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id, email="reenvioenv@teste.com")

    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)

    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 2


def test_enviar_convite_whatsapp_com_template_com_botao_inclui_token_no_parametro_do_botao(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite_com_botao(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    token = db_conn.execute("SELECT token FROM convites_usuario WHERE id = ?", (convite_id,)).fetchone()["token"]

    svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)

    params = json.loads(db_conn.execute("SELECT template_params FROM mensagem_fila").fetchone()["template_params"])
    bodies = [c for c in params["componentes"] if c["type"] == "body"]
    assert bodies and bodies[0]["parameters"][0]["text"] == "conviteenv@teste.com"
    botoes = [c for c in params["componentes"] if c["type"] == "button"]
    assert botoes == [
        {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": token}]}
    ]


def test_enviar_convite_whatsapp_sem_public_base_url_configurado_rejeita(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    with pytest.raises(ValueError, match="PUBLIC_BASE_URL"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 0


def test_template_convite_disponivel(db_conn):
    assert svc.template_convite_disponivel(db_conn) is False
    _seed_template_convite(db_conn)
    assert svc.template_convite_disponivel(db_conn) is True


# ── auxiliar: profissional com telefone ──────────────────────────────────────


def _prof_com_telefone(conn, email="novasenhawpp@teste.com", telefone="+5511999994444") -> int:
    prof_id = _seed_profissional(conn, email)
    conn.execute(
        "UPDATE pessoas SET telefone = ? WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (telefone, prof_id),
    )
    consentir_whatsapp(conn)
    return prof_id


def test_aceitar_convite_grava_telefone_em_e164_e_liga_recebidas(db_conn):
    admin_id = _seed_admin(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-convite', '+553184294661', 'text', '{}', '0')"
    )
    db_conn.commit()
    token = svc.convidar("tel164@teste.com", "colaborador", admin_id, db_conn)
    usuario_id = svc.aceitar_convite(token, "52998224725", "Novo Usuario", "(31) 98429-4661", "senha1234", db_conn)
    pessoa = db_conn.execute(
        "SELECT p.id, p.telefone FROM pessoas p JOIN usuarios u ON u.pessoa_id = p.id WHERE u.id = ?", (usuario_id,)
    ).fetchone()
    assert pessoa["telefone"] == "+5531984294661"
    recebida = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'w-convite'").fetchone()
    assert recebida["pessoa_id"] == pessoa["id"]


# ── convite ligado a pessoa já cadastrada (item 3.3) ─────────────────────────


def _pessoa_cadastrada(conn, cpf=None, telefone=None, email=None) -> int:
    # O administrador (usuário 1) vem antes: _seed_admin liga o usuário à pessoa de id 1.
    if not conn.execute("SELECT 1 FROM usuarios").fetchone():
        _seed_admin(conn)
    cur = conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, telefone, email) VALUES ('MARIA DO CADASTRO', ?, ?, ?)",
        (cpf, telefone, email),
    )
    conn.commit()
    return cur.lastrowid


def _convidar_ligado(conn, pessoa_id, email="ligado@teste.com") -> str:
    return svc.convidar(email, "colaborador", 1, conn, pessoa_id=pessoa_id)


def _aceitar(conn, token, cpf="52998224725", telefone="11999999999") -> int:
    return svc.aceitar_convite(token, cpf, "Nome Digitado", telefone, "senha1234", conn)


def _total_pessoas(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]


def test_convidar_com_pessoa_grava_pessoa_id(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn)
    token = _convidar_ligado(db_conn, pessoa_id)
    row = db_conn.execute("SELECT pessoa_id FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    assert row["pessoa_id"] == pessoa_id
    assert svc.listar_convites_pendentes(db_conn)[0]["pessoa_nome"] == "MARIA DO CADASTRO"


def test_convidar_com_pessoa_que_ja_tem_usuario_recusa(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="já tem acesso ao sistema"):
        svc.convidar("ligado@teste.com", "colaborador", admin_id, db_conn, pessoa_id=1)
    assert svc.listar_convites_pendentes(db_conn) == []


def test_convidar_com_pessoa_inexistente_recusa(db_conn):
    admin_id = _seed_admin(db_conn)
    with pytest.raises(ValueError, match="Cadastro não encontrado"):
        svc.convidar("ligado@teste.com", "colaborador", admin_id, db_conn, pessoa_id=999)
    assert svc.listar_convites_pendentes(db_conn) == []


def test_aceitar_convite_com_pessoa_nao_cria_pessoa_nova(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn, cpf="52998224725")
    token = _convidar_ligado(db_conn, pessoa_id)
    antes = _total_pessoas(db_conn)

    usuario_id = _aceitar(db_conn, token)

    assert _total_pessoas(db_conn) == antes
    usuario = db_conn.execute(
        "SELECT pessoa_id, papel, email, requer_troca_senha FROM usuarios WHERE id = ?", (usuario_id,)
    ).fetchone()
    assert (usuario["pessoa_id"], usuario["papel"], usuario["email"]) == (pessoa_id, "colaborador", "ligado@teste.com")
    # Quem aceita acabou de escolher a senha: não pode cair na troca obrigatória.
    assert usuario["requer_troca_senha"] == 0
    convite = db_conn.execute("SELECT usuario_criado_id FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    assert convite["usuario_criado_id"] == usuario_id


def test_aceitar_convite_com_pessoa_sem_cpf_grava_cpf_digitado(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn)
    token = _convidar_ligado(db_conn, pessoa_id)

    _aceitar(db_conn, token, cpf="529.982.247-25")

    assert db_conn.execute("SELECT cpf FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()["cpf"] == "52998224725"


def test_aceitar_convite_com_pessoa_com_cpf_diferente_recusa(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn, cpf="11144477735")
    token = _convidar_ligado(db_conn, pessoa_id)

    with pytest.raises(ValueError, match="CPF informado não confere"):
        _aceitar(db_conn, token)

    assert db_conn.execute("SELECT COUNT(*) FROM usuarios WHERE pessoa_id = ?", (pessoa_id,)).fetchone()[0] == 0
    assert db_conn.execute("SELECT usado_em FROM convites_usuario WHERE token = ?", (token,)).fetchone()[0] is None


def test_aceitar_convite_com_pessoa_completa_so_campos_vazios(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn, telefone="+5511988887777")
    token = _convidar_ligado(db_conn, pessoa_id)

    _aceitar(db_conn, token)

    pessoa = db_conn.execute("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    assert (pessoa["nome_completo"], pessoa["cpf"], pessoa["telefone"], pessoa["email"]) == (
        "MARIA DO CADASTRO",
        "52998224725",
        "+5511988887777",
        "ligado@teste.com",
    )
    auditados = db_conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'pessoas' AND entidade_id = ? AND acao = 'UPDATE'",
        (pessoa_id,),
    ).fetchone()[0]
    assert auditados == 1


def test_aceitar_convite_com_pessoa_que_ganhou_usuario_recusa(db_conn):
    pessoa_id = _pessoa_cadastrada(db_conn)
    token = _convidar_ligado(db_conn, pessoa_id)
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'outro@t.com', 'x', 'profissional')",
        (pessoa_id,),
    )
    db_conn.commit()

    with pytest.raises(ValueError, match="Este cadastro já tem acesso ao sistema"):
        _aceitar(db_conn, token)


def test_aceitar_convite_sem_pessoa_segue_criando_pessoa_nova(db_conn):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("avulso@teste.com", "colaborador", admin_id, db_conn)
    antes = _total_pessoas(db_conn)

    _aceitar(db_conn, token)

    assert _total_pessoas(db_conn) == antes + 1


def test_convidar_confere_convite_pendente_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    from datetime import UTC, datetime, timedelta

    admin_id = _seed_admin(db_conn)
    original = svc.repo.buscar_convite_pendente_por_email
    chamadas = []

    def outro_pedido(email, conn):
        chamadas.append(email)
        if len(chamadas) == 1:
            expira = (datetime.now(UTC) + timedelta(days=1)).isoformat()
            svc.repo.criar_convite("token-corrida", email, "profissional", None, admin_id, expira, conn)
            conn.commit()
            return None
        return original(email, conn)

    monkeypatch.setattr(svc.repo, "buscar_convite_pendente_por_email", outro_pedido)
    erro = None
    try:
        svc.convidar("corrida@teste.com", "profissional", admin_id, db_conn)
    except ValueError as e:
        erro = str(e)

    assert erro == "Já existe um convite pendente para este e-mail."
    total = db_conn.execute("SELECT COUNT(*) FROM convites_usuario WHERE email = ?", ("corrida@teste.com",)).fetchone()[
        0
    ]
    assert total == 1


def test_convidar_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Corrida', 'corrida@teste.com')")
    db_conn.commit()
    sql = (
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (2, 'corrida@teste.com', 'x', 'colaborador')"
    )
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_email", db_conn, sql, ())
    with pytest.raises(ValueError, match="Já existe um usuário cadastrado com este e-mail"):
        svc.convidar("corrida@teste.com", "profissional", admin_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM convites_usuario").fetchone()[0] == 0


def test_revogar_convite_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    sql = "UPDATE convites_usuario SET usado_em = CURRENT_TIMESTAMP, usuario_criado_id = 1 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_convite_por_id", db_conn, sql, (convite_id,))
    with pytest.raises(ValueError, match="Convite já foi utilizado"):
        svc.revogar_convite(convite_id, admin_id, db_conn)
    row = db_conn.execute("SELECT revogado_em FROM convites_usuario WHERE id = ?", (convite_id,)).fetchone()
    assert row["revogado_em"] is None


def test_enviar_convite_whatsapp_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    sql = "UPDATE convites_usuario SET revogado_em = CURRENT_TIMESTAMP WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_convite_por_id", db_conn, sql, (convite_id,))
    with pytest.raises(ValueError, match="revogado"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_aceitar_convite_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    token = svc.convidar("corrida@teste.com", "profissional", admin_id, db_conn)
    sql = "UPDATE convites_usuario SET revogado_em = CURRENT_TIMESTAMP WHERE token = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_convite_por_token", db_conn, sql, (token,))
    with pytest.raises(ValueError, match="Este convite foi revogado"):
        svc.aceitar_convite(token, "52998224725", "Corrida", "11999999999", "senha1234", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuarios WHERE email = 'corrida@teste.com'").fetchone()[0] == 0


def test_desativar_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    # o outro pedido transfere o papel de administrador para o profissional (há um só administrador)
    sql = "UPDATE usuarios SET papel = CASE id WHEN 1 THEN 'colaborador' ELSE 'administrador' END WHERE id IN (1, ?)"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_com_papel_por_id", db_conn, sql, (prof_id,))
    with pytest.raises(ValueError, match="transferir o papel"):
        svc.desativar(prof_id, admin_id, db_conn)
    assert db_conn.execute("SELECT ativo FROM usuarios WHERE id = ?", (prof_id,)).fetchone()["ativo"] == 1


def test_transferir_administrador_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    alvo_id = _seed_profissional(db_conn)
    sql = "UPDATE usuarios SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_usuario_com_papel_por_id", db_conn, sql, (alvo_id,), na_chamada=2
    )
    with pytest.raises(ValueError, match="Usuário de destino está inativo"):
        svc.transferir_administrador(admin_id, alvo_id, db_conn)
    assert _papel(db_conn, admin_id) == "administrador"
    assert _papel(db_conn, alvo_id) == "profissional"


def test_alterar_papel_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    prof_id = _seed_profissional(db_conn)
    sql = "UPDATE usuarios SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_usuario_com_papel_por_id", db_conn, sql, (prof_id,), na_chamada=2
    )
    with pytest.raises(ValueError, match="Usuário inativo"):
        svc.alterar_papel(prof_id, "colaborador", admin_id, db_conn)
    assert _papel(db_conn, prof_id) == "profissional"


def test_enviar_convite_whatsapp_confere_o_modelo_dentro_da_transacao(db_conn, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    admin_id = _seed_admin(db_conn)
    _seed_template_convite(db_conn)
    convite_id = _criar_convite_id(db_conn, admin_id)
    # o outro pedido desvincula o modelo entre a conferência de fora e o BEGIN IMMEDIATE
    sql = "UPDATE wapp_templates SET finalidade = NULL WHERE nome = 'tpl_convite'"
    outro_pedido_na_leitura(monkeypatch, svc.repo_msg, "buscar_template_por_finalidade", db_conn, sql, ())
    with pytest.raises(ValueError, match="modelo de mensagem do convite"):
        svc.enviar_convite_whatsapp(convite_id, admin_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


async def test_enviar_codigo_verificacao_admin_confere_o_papel_dentro_da_transacao(db_conn, monkeypatch):
    admin_id = _seed_admin(db_conn)
    _seed_template_codigo_nova_senha(db_conn)
    prof_id = _prof_com_telefone(db_conn)
    # o outro pedido transfere o papel de administrador para o profissional (há um só administrador)
    sql = "UPDATE usuarios SET papel = CASE id WHEN 1 THEN 'colaborador' ELSE 'administrador' END WHERE id IN (1, ?)"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_com_papel_por_id", db_conn, sql, (prof_id,))
    with pytest.raises(ValueError, match="administrador por aqui"):
        await svc.enviar_codigo_verificacao_admin(prof_id, admin_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM codigos_verificacao_whatsapp").fetchone()[0] == 0


def test_aceitar_convite_usa_o_convite_relido_dentro_da_transacao(db_conn, monkeypatch):
    pessoa_antiga = _pessoa_cadastrada(db_conn, email="antiga@teste.com")
    pessoa_mantida = _pessoa_cadastrada(db_conn, email="mantida@teste.com")
    token = _convidar_ligado(db_conn, pessoa_antiga)
    # a mesclagem feita por outro pedido move o convite para o cadastro que fica
    sql = "UPDATE convites_usuario SET pessoa_id = ? WHERE token = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_convite_por_token", db_conn, sql, (pessoa_mantida, token))
    usuario_id = _aceitar(db_conn, token)
    row = db_conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    assert row["pessoa_id"] == pessoa_mantida
