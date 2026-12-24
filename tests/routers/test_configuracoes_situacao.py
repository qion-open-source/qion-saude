from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel


def _cartao(html: str, titulo: str) -> str:
    return html.split(f'<div class="section-title">{titulo}</div>', 1)[1].split('<div class="card', 1)[0]


def _completar_pessoa(db, pessoa_id, logomarca=None):
    db.execute(
        "UPDATE pessoas SET data_nascimento = '1980-01-01', sexo = 'F', telefone = '+5516990000000', cep = '14000000', "
        "logradouro = 'Rua A', numero = '10', bairro = 'Centro', cidade = 'X', estado = 'SP', logomarca_foto = ? "
        "WHERE id = ?",
        (logomarca, pessoa_id),
    )
    db.commit()


def test_perfil_incompleto_lista_o_que_falta(client_autenticado):
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text, "Perfil")
    assert '<span class="badge badge-warning">Incompleto</span>' in cartao
    assert "Falta: Data de nascimento, Sexo, Telefone, Endereço, Logomarca." in cartao


def test_perfil_completo_sem_complemento(client_autenticado, db_conn_com_dados):
    _completar_pessoa(db_conn_com_dados, 1, logomarca="logo.png")
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text, "Perfil")
    assert '<span class="badge badge-success">Completo</span>' in cartao
    assert "Falta:" not in cartao


def test_logomarca_nao_conta_para_o_colaborador(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab_selo@teste.com")
    pessoa_id = db_conn_com_dados.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (uid,)).fetchone()[0]
    _completar_pessoa(db_conn_com_dados, pessoa_id)
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text, "Perfil")
    assert '<span class="badge badge-success">Completo</span>' in cartao


def test_empresa_profissional_e_certificado(client_autenticado):
    html = client_autenticado.get("/identity/configuracoes").text
    assert '<span class="badge badge-muted">Não cadastrada</span>' in _cartao(html, "Dados da Empresa (PJ)")
    profissional = _cartao(html, "Dados Profissionais")
    assert '<span class="badge badge-warning">Incompleto</span>' in profissional
    assert "Falta: Especialidade, Registro profissional, Assinatura." in profissional
    certificado = _cartao(html, "Certificado Digital (ICP-Brasil)")
    assert '<span class="badge badge-muted">Não instalado</span>' in certificado


def test_credenciais_que_nao_decifram_mostram_invalido(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (1, '123', 'lixo')"
    )
    db_conn_com_dados.execute(
        "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
        "VALUES (1, 'brevo', 'lixo', 'a@b.com')"
    )
    db_conn_com_dados.commit()
    html = client_autenticado.get("/identity/configuracoes").text
    for titulo in ("WhatsApp Business", "Recuperação de senha por e-mail (Brevo)"):
        cartao = _cartao(html, titulo)
        assert '<span class="badge badge-danger">Inválido</span>' in cartao, titulo
        assert '<small class="d-block text-muted text-sm">Chave não pôde ser lida.</small>' in cartao, titulo
