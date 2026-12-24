import re
from pathlib import Path

import pytest

from app.dependencies import criar_cookie_sessao
from app.services import pessoas_mesclagem as svc
from tests.conftest import criar_usuario_com_papel


def _pessoa(conn, nome, **campos) -> int:
    colunas = ["nome_completo", *campos]
    cur = conn.execute(
        f"INSERT INTO pessoas ({', '.join(colunas)}) VALUES ({', '.join('?' for _ in colunas)})",
        (nome, *campos.values()),
    )
    conn.commit()
    return cur.lastrowid


def _paciente(conn, pessoa_id) -> int:
    cur = conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    conn.commit()
    return cur.lastrowid


def _foto(conn) -> list:
    return [
        [tuple(r) for r in conn.execute(f"SELECT * FROM {tabela} ORDER BY id")]
        for tabela in ("pessoas", "pacientes", "usuarios", "log_auditoria")
    ]


@pytest.fixture
def mesclados(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    fica, sai = _pessoa(conn, "ANA FICA"), _pessoa(conn, "ANA SAI")
    paciente_fica, paciente_sai = _paciente(conn, fica), _paciente(conn, sai)
    svc.mesclar_pessoas(fica, sai, {}, 1, conn)
    return client_autenticado, conn, fica, sai, paciente_fica, paciente_sai


@pytest.mark.parametrize("sufixo", ["", "/editar"])
def test_tela_de_pessoa_mesclada_leva_a_que_ficou(mesclados, sufixo):
    client, _, fica, sai, *_ = mesclados

    resposta = client.get(f"/pessoas/{sai}{sufixo}", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == f"/pessoas/{fica}"


@pytest.mark.parametrize("sufixo", ["", "/editar"])
def test_tela_de_paciente_mesclado_leva_ao_que_ficou(mesclados, sufixo):
    client, _, _, _, paciente_fica, paciente_sai = mesclados

    resposta = client.get(f"/pacientes/{paciente_sai}{sufixo}", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == f"/pacientes/{paciente_fica}"


def test_envios_sobre_cadastro_mesclado_dao_404_sem_gravar(mesclados):
    client, conn, _, sai, _, paciente_sai = mesclados
    antes = _foto(conn)

    respostas = [
        client.post(f"/pessoas/{sai}/editar", data={"nome_completo": "OUTRO"}, follow_redirects=False),
        client.post(
            f"/pessoas/{sai}/tornar-usuario",
            data={"papel": "colaborador", "email": "novo@teste.com"},
            follow_redirects=False,
        ),
        client.post(f"/pacientes/{paciente_sai}/editar", data={"nome_completo": "OUTRO"}, follow_redirects=False),
    ]

    assert [r.status_code for r in respostas] == [404, 404, 404]
    assert _foto(conn) == antes


_HTMX = {"headers": {"HX-Request": "true"}}
_NUMERO = {"data": {"numero": "+5511988887777", "nome": "ANA SAI"}}
_ANEXO = {
    "data": {"data_aquisicao": "2026-03-10"},
    "files": {"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
}


def _linhas_ligadas(conn) -> list:
    return [
        conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
        for tabela in ("wapp_optin", "paciente_responsaveis", "paciente_anexos")
    ]


@pytest.mark.parametrize(
    ("metodo", "caminho", "extra"),
    [
        ("POST", "/pessoas/{sai}/optin", _NUMERO),
        ("POST", "/pessoas/{sai}/optout", _NUMERO),
        ("GET", "/pessoas/{sai}/optin-widget", _HTMX),
        ("POST", "/pessoas/{sai}/mesclar/buscar", {"data": {"q": "ana"}}),
        ("POST", "/pacientes/{paciente_sai}/desativar", {}),
        ("POST", "/pacientes/{paciente_sai}/reativar", {}),
        ("GET", "/pacientes/{paciente_sai}/responsaveis", {}),
        ("POST", "/pacientes/{paciente_sai}/responsaveis", {"data": {"grau": "tutor", "q": "BEATRIZ"}}),
        ("GET", "/pacientes/{paciente_sai}/perfil-clinico", {}),
        ("GET", "/pacientes/{paciente_sai}/perfil-clinico/galeria", {}),
        ("POST", "/pacientes/{paciente_sai}/anexos", _ANEXO),
        ("GET", "/documentos/pessoa/{sai}", {}),
        ("GET", "/whatsapp/optin/{sai}", {}),
        ("POST", "/whatsapp/optin/{sai}", {"json": {"numero": "+5511988887777"}}),
        ("POST", "/whatsapp/optout/{sai}", {"json": {"numero": "+5511988887777"}}),
    ],
)
def test_rota_com_id_de_cadastro_mesclado_da_404_sem_gravar(mesclados, monkeypatch, tmp_path, metodo, caminho, extra):
    client, conn, _, sai, _, paciente_sai = mesclados
    monkeypatch.setattr("app.services.pessoas._pasta_anexos", lambda: tmp_path)
    terceira = _pessoa(conn, "BEATRIZ")
    if "grau" in extra.get("data", {}):
        extra = {"data": {**extra["data"], "pessoa_id": terceira}}
    antes = _foto(conn), _linhas_ligadas(conn)

    url = caminho.format(sai=sai, paciente_sai=paciente_sai)
    resposta = client.request(metodo, url, follow_redirects=False, **extra)

    assert resposta.status_code == 404
    assert (_foto(conn), _linhas_ligadas(conn)) == antes
    assert list(tmp_path.iterdir()) == []


def test_sem_sessao_o_cadastro_mesclado_pede_login(mesclados):
    client, _, _, sai, *_ = mesclados
    client.cookies.clear()

    resposta = client.get(f"/pessoas/{sai}/optin-widget", follow_redirects=False)

    assert resposta.status_code == 302
    assert resposta.headers["location"] == "/identity/login"


def test_paciente_novo_nao_pre_seleciona_pessoa_mesclada(mesclados):
    client, _, _, sai, *_ = mesclados

    resposta = client.get(f"/pacientes/novo?pessoa_id={sai}")

    assert resposta.status_code == 200
    assert "ANA SAI" not in resposta.text


def test_paciente_novo_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    fica, sai = _pessoa(conn, "ANA FICA"), _pessoa(conn, "ANA SAI")
    svc.mesclar_pessoas(fica, sai, {}, 1, conn)
    antes = _foto(conn)

    resposta = client_autenticado.post(
        "/pacientes/novo", data={"pessoa_id_existente": str(sai), "q": "ANA SAI"}, follow_redirects=False
    )

    assert resposta.status_code == 422
    assert _foto(conn) == antes


# ---------- Lote 5: tela de mesclagem ----------

_BOTAO = ">Mesclar</button>"
_LINK = "Mesclar com outro cadastro"


@pytest.fixture
def par(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    mantida = _pessoa(conn, "CARLA DUARTE", telefone="+5511911110000")
    absorvida = _pessoa(conn, "CARLA DUARTE", email="carla@teste.com")
    return client_autenticado, conn, mantida, absorvida


def _logar(client, conn, papel) -> None:
    usuario = criar_usuario_com_papel(conn, papel, f"{papel}@mescla.com")
    client.cookies.set("qion_session", criar_cookie_sessao(usuario))


def _rotas(mantida, absorvida) -> list[tuple[str, str]]:
    return [
        ("get", f"/pessoas/{mantida}/mesclar"),
        ("post", f"/pessoas/{mantida}/mesclar/buscar"),
        ("get", f"/pessoas/{mantida}/mesclar/{absorvida}"),
        ("post", f"/pessoas/{mantida}/mesclar/{absorvida}"),
    ]


def _marcado(html, campo, lado) -> bool:
    return re.search(rf'name="escolha_{campo}" value="{lado}"\s+checked', html) is not None


def test_administrador_acessa_as_quatro_rotas(par):
    client, _, mantida, absorvida = par

    codigos = [
        client.request(
            metodo, url, data={"confirmar": "1"} if metodo == "post" else None, follow_redirects=False
        ).status_code
        for metodo, url in _rotas(mantida, absorvida)
    ]

    assert codigos == [200, 200, 200, 303]


@pytest.mark.parametrize("papel", ["colaborador", "profissional"])
def test_so_o_administrador_mescla(par, papel):
    client, conn, mantida, absorvida = par
    _logar(client, conn, papel)
    antes = _foto(conn)

    codigos = [
        client.request(
            metodo, url, data={"confirmar": "1"} if metodo == "post" else None, follow_redirects=False
        ).status_code
        for metodo, url in _rotas(mantida, absorvida)
    ]

    assert codigos == [403, 403, 403, 403]
    assert _foto(conn) == antes


def test_tela_inicial_sugere_a_possivel_duplicada(par):
    client, _, mantida, absorvida = par

    resposta = client.get(f"/pessoas/{mantida}/mesclar")

    assert resposta.status_code == 200
    assert f'href="/pessoas/{mantida}/mesclar/{absorvida}"' in resposta.text
    assert f'hx-post="/pessoas/{mantida}/mesclar/buscar" hx-params="q"' in resposta.text


def test_busca_traz_o_outro_cadastro_sem_o_proprio(par):
    client, _, mantida, absorvida = par

    resposta = client.post(f"/pessoas/{mantida}/mesclar/buscar", data={"q": "carla"})

    assert resposta.status_code == 200
    assert f'href="/pessoas/{mantida}/mesclar/{absorvida}"' in resposta.text
    assert f'href="/pessoas/{mantida}/mesclar/{mantida}"' not in resposta.text


def test_tela_de_cadastro_mesclado_leva_a_que_ficou(par):
    client, conn, mantida, absorvida = par
    svc.mesclar_pessoas(mantida, absorvida, {}, 1, conn)

    resposta = client.get(f"/pessoas/{absorvida}/mesclar", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == f"/pessoas/{mantida}"


def test_comparacao_marca_o_lado_pela_regra(par):
    client, conn, mantida, absorvida = par
    _paciente(conn, absorvida)

    html = client.get(f"/pessoas/{mantida}/mesclar/{absorvida}").text

    assert _marcado(html, "nome_completo", "mantida")
    assert _marcado(html, "telefone", "mantida")
    assert _marcado(html, "email", "absorvida")
    assert _marcado(html, "endereco", "mantida")
    assert f'href="/pessoas/{absorvida}/mesclar/{mantida}"' in html
    assert "1 cadastro de paciente" in html
    assert "não se desfaz pela tela" in html
    assert _BOTAO in html


def test_comparacao_com_bloqueio_nao_tem_botao(par):
    client, conn, mantida, absorvida = par
    conn.execute("UPDATE pessoas SET cpf = '52998224725' WHERE id = ?", (mantida,))
    conn.execute("UPDATE pessoas SET cpf = '11144477735' WHERE id = ?", (absorvida,))
    conn.commit()

    resposta = client.get(f"/pessoas/{mantida}/mesclar/{absorvida}")

    assert resposta.status_code == 200
    assert "CPFs diferentes" in resposta.text
    assert _BOTAO not in resposta.text


def test_envio_sem_confirmacao_nao_muda_nada(par):
    client, conn, mantida, absorvida = par
    antes = _foto(conn)

    resposta = client.post(f"/pessoas/{mantida}/mesclar/{absorvida}", data={"escolha_email": "mantida"})

    assert resposta.status_code == 422
    assert "Marque a confirmação para mesclar." in resposta.text
    assert _marcado(resposta.text, "email", "mantida")
    assert _foto(conn) == antes


# Item 1.127: cadastro do endereço já mesclado é estado (409); escolha de campo inválida é formulário (422).
@pytest.mark.parametrize(
    ("dados", "codigo"),
    [({"confirmar": "1"}, 409), ({"confirmar": "1", "escolha_cpf": "absorvida"}, 422)],
)
def test_envio_recusado_pelo_servico_nao_muda_nada(par, dados, codigo):
    client, conn, mantida, absorvida = par
    if "escolha_cpf" not in dados:
        conn.execute("UPDATE pessoas SET mesclada_em_id = 1 WHERE id = ?", (absorvida,))
        conn.commit()
    antes = _foto(conn)

    resposta = client.post(f"/pessoas/{mantida}/mesclar/{absorvida}", data=dados, follow_redirects=False)

    assert resposta.status_code == codigo
    assert "já foi mesclado" in resposta.text or "Escolha de campo inválida." in resposta.text
    assert _foto(conn) == antes


# Item 25.23: o cadastro do próprio administrador, sem telefone, receberia o do outro; isso só pelo perfil.
def test_mesclagem_que_troca_o_telefone_do_proprio_administrador_e_recusada(par):
    client, conn, mantida, _ = par
    proprio = conn.execute("SELECT pessoa_id FROM usuarios WHERE papel = 'administrador'").fetchone()[0]
    antes = _foto(conn)

    resposta = client.post(f"/pessoas/{proprio}/mesclar/{mantida}", data={"confirmar": "1"}, follow_redirects=False)

    assert resposta.status_code == 403
    assert "O seu telefone só pode ser trocado no seu perfil" in resposta.text
    assert _foto(conn) == antes


def test_mesclagem_pela_tela_mostra_o_resumo(par):
    client, conn, mantida, absorvida = par
    _paciente(conn, absorvida)

    resposta = client.post(
        f"/pessoas/{mantida}/mesclar/{absorvida}",
        data={"confirmar": "1", "escolha_email": "absorvida"},
        follow_redirects=False,
    )

    assert resposta.status_code == 303
    destino = resposta.headers["location"]
    assert destino == f"/pessoas/{mantida}?mesclagem={absorvida}"
    linha = conn.execute("SELECT ativo, mesclada_em_id FROM pessoas WHERE id = ?", (absorvida,)).fetchone()
    assert tuple(linha) == (0, mantida)
    pagina = client.get(destino).text
    assert "Cadastros mesclados." in pagina
    assert "1 cadastro de paciente" in pagina
    assert "data-alert-fixo" in pagina


def test_resumo_da_mesclagem_nao_vem_da_url(par):
    client, _, mantida, _ = par

    pagina = client.get(f"/pessoas/{mantida}?mesclagem=ok&pacientes=5").text

    assert "Cadastros mesclados." not in pagina
    assert "5 cadastros de paciente" not in pagina


def test_alerta_de_mesclagem_de_cadastro_que_nao_saiu_daqui_nao_aparece(par):
    client, _, mantida, absorvida = par

    pagina = client.get(f"/pessoas/{mantida}?mesclagem={absorvida}").text

    assert "Cadastros mesclados." not in pagina


def test_alerta_fixo_nao_fecha_sozinho():
    texto = (Path(__file__).resolve().parents[2] / "app/static/js/modules/ui.js").read_text(encoding="utf-8")

    assert "!el.hasAttribute('data-alert-fixo')" in texto


@pytest.mark.parametrize(("papel", "aparece"), [(None, True), ("colaborador", False)])
def test_botao_no_cabecalho_so_para_o_administrador(par, papel, aparece):
    client, conn, mantida, _ = par
    paciente = _paciente(conn, mantida)
    if papel:
        _logar(client, conn, papel)

    for url in (f"/pessoas/{mantida}", f"/pacientes/{paciente}"):
        resposta = client.get(url)
        assert resposta.status_code == 200
        assert (_LINK in resposta.text) is aparece, url
        assert (f'href="/pessoas/{mantida}/mesclar"' in resposta.text) is aparece, url
