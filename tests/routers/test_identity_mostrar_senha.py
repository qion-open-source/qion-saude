import hashlib
import re
from pathlib import Path

import pytest

from app.settings import settings

RAIZ = Path(__file__).resolve().parents[2]
_IDENTITY = RAIZ / "app" / "templates" / "identity"
_TELAS = ("login", "recuperar_senha", "alterar_senha", "redefinir_senha", "aceitar_convite", "setup", "perfil")
_SCRIPT = '<script src="/static/js/modules/mostrar-senha.js?v={{ _sv }}"></script>'
_INPUT_SENHA = re.compile(r'<input type="password" id="(\w+)"')
_CAMPO_COM_BOTAO = re.compile(
    r'<div class="campo-senha">\s*<input type="password" id="(\w+)"[^>]*>\s*'
    r'\{\{ ui\.botao_mostrar_senha\("(\w+)"\) \}\}\s*</div>'
)


def _template(nome: str) -> str:
    return (_IDENTITY / f"{nome}.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("tela", _TELAS)
def test_todo_campo_de_senha_da_tela_tem_o_botao_mostrar(tela):
    texto = _template(tela)
    campos = _INPUT_SENHA.findall(texto)
    com_botao = _CAMPO_COM_BOTAO.findall(texto)

    assert campos
    assert [campo for campo, _ in com_botao] == campos
    assert all(campo == alvo for campo, alvo in com_botao)


@pytest.mark.parametrize("tela", _TELAS)
def test_tela_importa_a_macro_e_carrega_o_script(tela):
    texto = _template(tela)

    assert '{% import "partials/_macros/ui.html" as ui' in texto
    assert texto.count(_SCRIPT) == 1


def test_login_mostra_o_botao_e_comeca_pelo_doctype(client):
    resp = client.get("/identity/login")

    assert resp.status_code == 200
    assert resp.text.startswith("<!DOCTYPE html>")
    assert (
        '<button type="button" class="campo-senha-botao" data-mostrar-senha="senha"\n'
        '        aria-controls="senha" aria-pressed="false" aria-label="Mostrar senha">Mostrar</button>'
    ) in resp.text
    assert "/static/js/modules/mostrar-senha.js?v=" in resp.text


def test_alterar_senha_mostra_os_3_botoes(client_autenticado):
    resp = client_autenticado.get("/identity/alterar-senha")

    assert resp.status_code == 200
    for campo in ("senha_atual", "senha_nova", "senha_nova_confirm"):
        assert f'data-mostrar-senha="{campo}"' in resp.text
    assert resp.text.count('class="campo-senha-botao"') == 3
    assert resp.text.index("/static/js/modules/mostrar-senha.js?v=") < resp.text.index(
        "/static/js/pages/alterar-senha.js?v="
    )


def test_recuperar_senha_codigo_mostra_os_2_botoes(client):
    resp = client.get("/identity/recuperar-senha/codigo", params={"email": "fulano@test.com"})

    assert resp.status_code == 200
    assert 'data-mostrar-senha="senha_nova"' in resp.text
    assert 'data-mostrar-senha="senha_nova_confirm"' in resp.text


def test_setup_mostra_os_2_botoes(client, monkeypatch):
    monkeypatch.setattr(settings, "primeiro_acesso_hash", hashlib.sha256(b"X").hexdigest(), raising=False)

    resp = client.get("/identity/setup")

    assert resp.status_code == 200
    assert resp.text.startswith("<!DOCTYPE html>")
    assert 'data-mostrar-senha="senha"' in resp.text
    assert 'data-mostrar-senha="senha_confirm"' in resp.text


def test_forms_css_esconde_o_olho_do_edge_so_no_campo_com_botao():
    css = (RAIZ / "app" / "static" / "css" / "forms.css").read_text(encoding="utf-8")
    tokens = (RAIZ / "app" / "static" / "css" / "tokens.css").read_text(encoding="utf-8")

    assert ".campo-senha input::-ms-reveal {\n    display: none;\n}" in css
    assert ".campo-senha-botao {" in css
    assert "--campo-senha-botao-w:" in tokens


def test_campos_e_botao_usam_border_box_tambem_nas_telas_standalone():
    css = (RAIZ / "app" / "static" / "css" / "forms.css").read_text(encoding="utf-8")
    regra_campos = css.split(".input {\n", 1)[1].split("}", 1)[0]
    regra_botao = css.split(".campo-senha-botao {\n", 1)[1].split("}", 1)[0]

    assert "box-sizing: border-box;" in regra_campos
    assert "box-sizing: border-box;" in regra_botao


def test_script_alterna_tipo_aria_pressed_e_rotulo():
    js_path = RAIZ / "app" / "static" / "js" / "modules" / "mostrar-senha.js"

    assert js_path.exists()
    js = js_path.read_text(encoding="utf-8")
    assert "[data-mostrar-senha]" in js
    assert "campo.type = mostrar ? 'text' : 'password';" in js
    assert "botao.setAttribute('aria-pressed', mostrar ? 'true' : 'false');" in js
    assert "botao.textContent = mostrar ? 'Ocultar' : 'Mostrar';" in js
    assert "if (evt.defaultPrevented) return;" in js


def test_validation_js_acha_a_mensagem_de_erro_fora_do_campo_senha():
    js = (RAIZ / "app" / "static" / "js" / "modules" / "validation.js").read_text(encoding="utf-8")

    assert "pai.classList.contains('campo-senha') ? pai.parentElement : pai" in js
    assert "campo.parentElement.querySelector('.error-msg')" not in js
