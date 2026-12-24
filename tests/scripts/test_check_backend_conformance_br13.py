import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_achados():
    cbc.violations.clear()
    cbc.warnings.clear()
    yield
    cbc.violations.clear()
    cbc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _rodar(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "rota.py"
    p.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(cbc, "ROUTERS_DIR", _DiretorioFalso([p]))
    cbc.check_br13()
    return cbc.violations["BR13"]


def test_texto_literal_e_sinalizado(tmp_path, monkeypatch):
    achados = _rodar(tmp_path, monkeypatch, 'def f():\n    return HTMLResponse("Não encontrado", status_code=404)\n')
    assert [(a[0], a[1]) for a in achados] == [("rota.py", 2)]


def test_texto_em_content_e_f_string_sao_sinalizados(tmp_path, monkeypatch):
    conteudo = 'a = HTMLResponse(content="Erro", status_code=500)\nb = HTMLResponse(f"<p>{x}</p>", status_code=404)\n'
    assert len(_rodar(tmp_path, monkeypatch, conteudo)) == 2


def test_plain_text_response_com_texto_literal_e_sinalizado(tmp_path, monkeypatch):
    conteudo = 'a = PlainTextResponse("Texto não encontrado", status_code=404)\nb = PlainTextResponse(texto)\n'
    assert [(a[0], a[1]) for a in _rodar(tmp_path, monkeypatch, conteudo)] == [("rota.py", 1)]


def test_resposta_vazia_nao_e_sinalizada(tmp_path, monkeypatch):
    assert _rodar(tmp_path, monkeypatch, 'r = HTMLResponse("", status_code=204)\n') == []


def test_conteudo_de_variavel_nao_e_sinalizado(tmp_path, monkeypatch):
    assert _rodar(tmp_path, monkeypatch, "r = HTMLResponse(html, status_code=200)\n") == []


def test_br13_e_vinculante_e_nao_aviso(tmp_path, monkeypatch):
    _rodar(tmp_path, monkeypatch, 'r = HTMLResponse("Erro", status_code=500)\n')
    assert len(cbc.violations["BR13"]) == 1
    assert cbc.warnings["BR13"] == []


def test_noqa_br13_suprime(tmp_path, monkeypatch):
    conteudo = 'r = HTMLResponse("ok", status_code=200)  # noqa: BR13 -- resposta para provedor externo\n'
    assert _rodar(tmp_path, monkeypatch, conteudo) == []


def test_json_com_chave_erro_e_sinalizado(tmp_path, monkeypatch):
    conteudo = 'a = JSONResponse({"erro": "Não encontrado"}, status_code=404)\nb = JSONResponse({"ok": True})\n'
    assert [(a[0], a[1]) for a in _rodar(tmp_path, monkeypatch, conteudo)] == [("rota.py", 1)]


def test_texto_da_excecao_em_html_e_sinalizado(tmp_path, monkeypatch):
    conteudo = "try:\n    f()\nexcept ValueError as e:\n    r = HTMLResponse(str(e), status_code=422)\n"
    assert [(a[0], a[1]) for a in _rodar(tmp_path, monkeypatch, conteudo)] == [("rota.py", 4)]


def test_str_de_outro_valor_nao_e_sinalizado(tmp_path, monkeypatch):
    assert _rodar(tmp_path, monkeypatch, "r = HTMLResponse(str(contar(conn)))\n") == []


# Item 1.107 do painel Achados de Uso: o str(e) também é visto dentro de outra chamada.
def test_texto_da_excecao_dentro_de_outra_chamada_e_sinalizado(tmp_path, monkeypatch):
    conteudo = "try:\n    f()\nexcept ValueError as e:\n    r = HTMLResponse(_esc(str(e)), status_code=422)\n"
    assert [(a[0], a[1]) for a in _rodar(tmp_path, monkeypatch, conteudo)] == [("rota.py", 4)]


def test_str_de_outro_valor_dentro_de_outra_chamada_nao_e_sinalizado(tmp_path, monkeypatch):
    assert _rodar(tmp_path, monkeypatch, "r = HTMLResponse(_esc(str(contar(conn))))\n") == []
