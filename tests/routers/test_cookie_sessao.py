import ast
from pathlib import Path

import pytest
from fastapi.responses import RedirectResponse

import app.routers.identity as identity
import app.settings as configuracao

_APP = Path(__file__).resolve().parents[2] / "app"


@pytest.mark.parametrize("seguro", [True, False], ids=["secure", "sem_secure"])
def test_gravar_sessao_marca_httponly_samesite_e_secure(monkeypatch, seguro):
    monkeypatch.setattr(configuracao.settings, "secure_cookies", seguro)
    resp = RedirectResponse("/atendimento", status_code=303)
    identity._gravar_sessao(resp, "token-de-teste", 60)
    cabecalho = resp.headers["set-cookie"]
    assert cabecalho.startswith("qion_session=token-de-teste;")
    assert "HttpOnly" in cabecalho
    assert "SameSite=lax" in cabecalho
    assert "Max-Age=60" in cabecalho
    assert ("Secure" in cabecalho) is seguro


# Item 19.186: vale o nome em qualquer forma (atributo, getattr, cabeçalho em texto ou bytes), e só o _gravar_sessao de
# identity.py fica de fora. Apagar a sessão é sempre delete_cookie("qion_session").
def _cookies_fora_do_lugar(texto, caminho):
    arvore = ast.parse(texto)
    permitidos = set()
    if caminho == "app/routers/identity.py":
        for funcao in arvore.body:
            if isinstance(funcao, ast.FunctionDef) and funcao.name == "_gravar_sessao":
                permitidos |= {id(no) for no in ast.walk(funcao)}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and ast.unparse(no).endswith(".delete_cookie('qion_session')"):
            permitidos.add(id(no.func))
    fora = []
    for no in ast.walk(arvore):
        nome = no.attr if isinstance(no, ast.Attribute) else no.value if isinstance(no, ast.Constant) else None
        if isinstance(nome, bytes):
            nome = nome.decode("latin-1")
        if not isinstance(nome, str) or id(no) in permitidos:
            continue
        if nome.strip().lower().replace("_", "-") in ("set-cookie", "delete-cookie"):
            fora.append(f"{caminho}:{no.lineno}")
    return fora


# Item 25.8 (F10-06): um set_cookie copiado numa rota nova pode sair sem SameSite ou sem HttpOnly.
def test_so_gravar_sessao_grava_cookie():
    fora = []
    for arquivo in sorted(_APP.rglob("*.py")):
        caminho = arquivo.relative_to(_APP.parent).as_posix()
        fora += _cookies_fora_do_lugar(arquivo.read_text(encoding="utf-8"), caminho)
    assert fora == []


@pytest.mark.parametrize(
    "codigo",
    [
        'resp.set_cookie("a", "b")',
        'getattr(resp, "set_cookie")("a", "b")',
        'gravar = resp.set_cookie\ngravar("a", "b")',
        'resp.headers.append("set-cookie", "a=b")',
        'resp.headers["Set-Cookie"] = "a=b"',
        'resp.raw_headers.append((b"set-cookie", b"a=b"))',
        'def _gravar_sessao(resp):\n    resp.set_cookie("a", "b")',
        'resp.delete_cookie("outro")',
    ],
    ids=["direto", "getattr", "guardado", "append", "item", "bytes", "mesmo_nome_em_outro_arquivo", "apaga_outro"],
)
def test_cookie_gravado_fora_do_lugar_e_acusado(codigo):
    assert _cookies_fora_do_lugar(codigo, "app/routers/novo.py") != []


def test_apagar_a_sessao_nao_e_acusado():
    assert _cookies_fora_do_lugar('resp.delete_cookie("qion_session")', "app/routers/novo.py") == []


def test_login_devolve_cookie_httponly_e_samesite(client, db_conn_com_dados):
    resp = client.post("/identity/login", data={"email": "prof@teste.com", "senha": "senha123"}, follow_redirects=False)
    assert resp.status_code == 303
    cabecalho = resp.headers["set-cookie"]
    assert cabecalho.startswith("qion_session=")
    assert "HttpOnly" in cabecalho
    assert "SameSite=lax" in cabecalho
