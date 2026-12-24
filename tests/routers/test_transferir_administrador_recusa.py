from tests.conftest import criar_usuario_com_papel


def test_destino_com_email_proprio_mostra_a_recusa_na_tela(client_autenticado, db_conn_com_dados):
    alvo_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "alvo@teste.com")
    for usuario_id in (1, alvo_id):
        db_conn_com_dados.execute(
            "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
            "VALUES (?, 'brevo', 'x', 'clinica@teste.com')",
            (usuario_id,),
        )
    db_conn_com_dados.commit()

    resp = client_autenticado.post(f"/identity/usuarios/{alvo_id}/transferir-administrador", follow_redirects=False)

    assert resp.status_code == 422
    assert "já tem configuração de e-mail" in resp.text
    papel = db_conn_com_dados.execute("SELECT papel FROM usuarios WHERE id = ?", (alvo_id,)).fetchone()["papel"]
    assert papel == "colaborador"
