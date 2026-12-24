"""Item 19.168: pela tela, o responsável desvinculado pode ser vinculado de novo, com outro grau."""


def test_desvincular_e_vincular_de_novo_pela_tela(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Mae Teste', '33333333333', 'mae@teste.com')"
    )
    db_conn_com_dados.commit()
    pessoa_id = db_conn_com_dados.execute("SELECT id FROM pessoas WHERE cpf = '33333333333'").fetchone()["id"]
    assert (
        client_autenticado.post(
            "/pacientes/1/responsaveis", data={"pessoa_id": str(pessoa_id), "grau": "pai"}
        ).status_code
        == 200
    )
    rel_id = db_conn_com_dados.execute(
        "SELECT id FROM paciente_responsaveis WHERE paciente_id = 1 AND pessoa_id = ?", (pessoa_id,)
    ).fetchone()["id"]
    assert client_autenticado.delete(f"/pacientes/1/responsaveis/{rel_id}").status_code == 200

    resp = client_autenticado.post("/pacientes/1/responsaveis", data={"pessoa_id": str(pessoa_id), "grau": "mae"})

    assert resp.status_code == 200
    assert "Mae Teste" in resp.text
    linha = db_conn_com_dados.execute(
        "SELECT ativo, grau_proximidade FROM paciente_responsaveis WHERE id = ?", (rel_id,)
    ).fetchone()
    assert tuple(linha) == (1, "mae")
