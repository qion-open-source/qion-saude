from urllib.parse import parse_qs, urlsplit

import pytest

from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel

_EMAIL = "par.suspeito@teste.com"
_TELEFONE = "+5511977776666"
_BOTAO = 'href="/pessoas/duplicidades"'


def _pessoa(conn, nome, **campos) -> int:
    colunas = ["nome_completo", *campos]
    cur = conn.execute(
        f"INSERT INTO pessoas ({', '.join(colunas)}) VALUES ({', '.join('?' for _ in colunas)})",
        (nome, *campos.values()),
    )
    conn.commit()
    return cur.lastrowid


def _logar(client, conn, papel) -> None:
    usuario = criar_usuario_com_papel(conn, papel, f"{papel}@duplicidade.com")
    client.cookies.set("qion_session", criar_cookie_sessao(usuario))


def _gravado(conn) -> list:
    return [
        [tuple(r) for r in conn.execute(f"SELECT * FROM {tabela} ORDER BY id")]
        for tabela in ("pessoas_nao_duplicadas", "log_auditoria")
    ]


@pytest.fixture
def par(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    a = _pessoa(conn, "ZILDA PARELHA", email=_EMAIL, telefone=_TELEFONE)
    b = _pessoa(conn, "ZILDA PARELHA", email=_EMAIL, telefone=_TELEFONE)
    return client_autenticado, conn, a, b


def _link_comparar(a, b) -> str:
    return f'href="/pessoas/{a}/mesclar/{b}?'


@pytest.mark.parametrize("caminho", ["/pessoas/duplicidades", "/pessoas/duplicidades/lista"])
def test_administrador_ve_o_par_com_o_motivo_e_sem_o_contato(par, caminho):
    client, _, a, b = par

    resposta = client.get(caminho)

    assert resposta.status_code == 200
    assert _link_comparar(a, b) in resposta.text
    assert f'href="/pessoas/{a}"' in resposta.text and f'href="/pessoas/{b}"' in resposta.text
    assert "mesmo e-mail, mesmo nome, mesmo telefone e primeiro nome" in resposta.text
    assert _EMAIL not in resposta.text
    assert "97777" not in resposta.text


def test_busca_sem_resultado_mostra_o_estado_vazio(par):
    client, _, a, b = par

    resposta = client.get("/pessoas/duplicidades/lista?q=inexistente")

    assert resposta.status_code == 200
    assert _link_comparar(a, b) not in resposta.text
    assert 'class="empty-state"' in resposta.text


@pytest.mark.parametrize("papel", ["colaborador", "profissional"])
def test_demais_papeis_recebem_403_sem_gravar(par, papel):
    client, conn, a, b = par
    marca = conn.execute("INSERT INTO pessoas_nao_duplicadas (pessoa_a_id, pessoa_b_id) VALUES (?, ?)", (a, b))
    conn.commit()
    _logar(client, conn, papel)
    antes = _gravado(conn)

    respostas = [
        client.get("/pessoas/duplicidades", follow_redirects=False),
        client.get("/pessoas/duplicidades/lista", follow_redirects=False),
        client.post(
            "/pessoas/duplicidades/nao-duplicidade",
            data={"pessoa_a_id": a, "pessoa_b_id": b},
            follow_redirects=False,
        ),
        client.post(f"/pessoas/duplicidades/{marca.lastrowid}/desfazer", follow_redirects=False),
    ]

    assert [r.status_code for r in respostas] == [403, 403, 403, 403]
    assert _gravado(conn) == antes


def test_marcar_e_desfazer_voltam_para_a_mesma_pagina_e_busca(par):
    client, conn, a, b = par
    volta = {"ret_page": "2", "ret_q": "zilda", "ret_page_size": "20"}

    marcou = client.post(
        "/pessoas/duplicidades/nao-duplicidade",
        data={"pessoa_a_id": a, "pessoa_b_id": b, **volta},
        follow_redirects=False,
    )

    assert marcou.status_code == 303
    destino = urlsplit(marcou.headers["location"])
    assert destino.path == "/pessoas/duplicidades"
    assert parse_qs(destino.query) == {"page": ["2"], "q": ["zilda"], "page_size": ["20"]}
    assert _link_comparar(a, b) not in client.get("/pessoas/duplicidades").text
    marcados = client.get("/pessoas/duplicidades?marcados=1").text
    marca_id = conn.execute("SELECT id FROM pessoas_nao_duplicadas").fetchone()["id"]
    assert f'action="/pessoas/duplicidades/{marca_id}/desfazer"' in marcados
    assert "Voltar a mostrar" in marcados
    assert _EMAIL not in marcados and "97777" not in marcados

    desfez = client.post(f"/pessoas/duplicidades/{marca_id}/desfazer", data=volta, follow_redirects=False)

    assert desfez.status_code == 303
    destino = urlsplit(desfez.headers["location"])
    assert destino.path == "/pessoas/duplicidades"
    assert parse_qs(destino.query) == {"page": ["2"], "q": ["zilda"], "page_size": ["20"], "marcados": ["1"]}
    assert _link_comparar(a, b) in client.get("/pessoas/duplicidades").text


@pytest.mark.parametrize(
    ("caminho", "dados", "codigo"),
    [
        ("/pessoas/duplicidades/nao-duplicidade", "mesmo", 422),
        ("/pessoas/duplicidades/9999/desfazer", None, 404),
    ],
)
def test_pedido_invalido_nao_grava(par, caminho, dados, codigo):
    client, conn, a, _ = par
    antes = _gravado(conn)

    resposta = client.post(caminho, data={"pessoa_a_id": a, "pessoa_b_id": a} if dados else {}, follow_redirects=False)

    assert resposta.status_code == codigo
    assert _gravado(conn) == antes


def test_botao_em_pessoas_so_para_o_administrador(client_autenticado, db_conn_com_dados):
    assert _BOTAO in client_autenticado.get("/pessoas/").text

    _logar(client_autenticado, db_conn_com_dados, "colaborador")

    assert _BOTAO not in client_autenticado.get("/pessoas/").text
