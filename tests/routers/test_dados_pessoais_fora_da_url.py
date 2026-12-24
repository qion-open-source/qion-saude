import inspect
import re
from pathlib import Path

from fastapi.routing import iter_route_contexts

from app.main import app
from app.services import identity as svc_identity
from app.settings import settings

_RAIZ = Path(__file__).resolve().parents[2]
_DADO_PESSOAL = {"numero", "telefone", "celular", "email", "cpf"}
_BUSCA_DE_PESSOA = re.compile(r"buscar_pessoas_autocomplete\(|listar_pacientes\(")
# Decisão do item 3.45: a busca das listas fica na URL (voltar e F5 da lista guardam o filtro).
_LISTAS_COM_BUSCA_NA_URL = {"/pacientes/", "/pacientes/buscar"}
_URL_COM_DADO_NO_CODIGO = re.compile(r"[?&](?:numero|telefone|celular|email|cpf)=\{")
_LINK_COM_DADO = re.compile(r"""(?:href|hx-get|action)=["'][^"']*\?[^"']*\b(?:numero|telefone|celular|email|cpf)=""")


def _rotas_get():
    for rota in iter_route_contexts(app.routes):
        if "GET" in (rota.methods or set()) and getattr(rota, "dependant", None) is not None:
            yield rota


# Itens 3.45 e 3.46 do painel "Backlog Achados de Uso": telefone, e-mail e CPF não vão na URL (log de acesso).
def test_rota_get_nao_le_telefone_email_ou_cpf_da_url():
    achadas = sorted(
        (rota.path, sorted({p.alias for p in rota.dependant.query_params} & _DADO_PESSOAL))
        for rota in _rotas_get()
        if {p.alias for p in rota.dependant.query_params} & _DADO_PESSOAL
    )
    assert achadas == []


def test_busca_de_pessoa_por_get_so_nas_listas():
    achadas = {rota.path for rota in _rotas_get() if _BUSCA_DE_PESSOA.search(inspect.getsource(rota.dependant.call))}
    assert sorted(achadas) == sorted(_LISTAS_COM_BUSCA_NA_URL)


def test_template_nao_monta_link_com_telefone_email_ou_cpf():
    achados = [
        f"{caminho.relative_to(_RAIZ).as_posix()}:{n}"
        for caminho in sorted((_RAIZ / "app" / "templates").rglob("*.html"))
        for n, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), 1)
        if _LINK_COM_DADO.search(linha)
    ]
    assert achados == []


def test_codigo_nao_monta_url_com_telefone_email_ou_cpf():
    achados = [
        f"{caminho.relative_to(_RAIZ).as_posix()}:{n}"
        for caminho in sorted((_RAIZ / "app").rglob("*.py"))
        for n, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), 1)
        if _URL_COM_DADO_NO_CODIGO.search(linha)
    ]
    assert achados == []


def test_link_do_codigo_de_senha_nao_leva_o_email(monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    usuario = {"email": "fulano@t.com", "nome_completo": "Fulano de Tal"}

    _assunto, texto, corpo_html = svc_identity.montar_email_codigo("recuperar_senha", usuario, "123456")

    assert "https://clinica.example/identity/recuperar-senha/codigo" in texto
    assert "fulano" not in (texto + corpo_html).replace("Fulano", "")
    assert "?email=" not in texto + corpo_html


def test_tela_do_codigo_nao_preenche_email_vindo_da_url(client):
    resp = client.get("/identity/recuperar-senha/codigo", params={"email": "fulano@t.com"})
    assert resp.status_code == 200
    assert "fulano@t.com" not in resp.text


def _recebida(db, de_numero):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES ('w-url', ?, 'text', 'Oi', '{}', '0')",
        (de_numero,),
    )
    db.commit()
    return db.execute("SELECT id FROM wapp_mensagens_recebidas WHERE wamid = 'w-url'").fetchone()[0]


def test_novo_paciente_pega_o_telefone_da_mensagem_recebida(client_autenticado, db_conn_com_dados):
    rid = _recebida(db_conn_com_dados, "+5511977776666")
    resp = client_autenticado.get("/pacientes/novo", params={"mensagem_recebida_id": rid})
    assert resp.status_code == 200
    assert 'value="(11) 97777-6666"' in resp.text


def test_novo_paciente_ignora_telefone_na_url(client_autenticado):
    resp = client_autenticado.get("/pacientes/novo", params={"telefone": "+5511977776666"})
    assert resp.status_code == 200
    assert "97777-6666" not in resp.text


def test_fila_nova_ignora_numero_na_url(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova", params={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "+5511977776666" not in resp.text


def test_rotas_do_chat_com_telefone_nao_aceitam_get(client_autenticado):
    for caminho in (
        "/mensageria/chat/conversa",
        "/mensageria/chat/salvar-contato",
        "/mensageria/chat/vincular-contato/buscar",
    ):
        assert client_autenticado.get(caminho, params={"numero": "+5511977776666"}).status_code == 405, caminho


def test_busca_de_paciente_do_agendamento_vai_por_post(client_autenticado):
    caminho = "/atendimento/pacientes/buscar"
    assert client_autenticado.get(caminho, params={"q": "Paciente"}).status_code == 405
    resp = client_autenticado.post(caminho, data={"q": "Paciente"})
    assert resp.status_code == 200
    assert resp.json()[0]["nome"] == "Paciente Teste"
