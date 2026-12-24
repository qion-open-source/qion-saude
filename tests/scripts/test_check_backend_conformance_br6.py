import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_avisos():
    cbc.warnings.clear()
    yield
    cbc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add_warning() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    """Substitui ROUTERS_DIR nos testes -- expõe só o .glob() usado por check_br6()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _avisos(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "rota.py"
    p.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(cbc, "ROUTERS_DIR", _DiretorioFalso([p]))
    cbc.check_br6()
    return cbc.warnings["BR6"]


TOGGLE = """
@router.post("/{obj_id}/ativar")
async def post_ativar(obj_id: int):
    erro = None
    try:
        svc.reativar(obj_id)
    except ValueError as e:
        erro = str(e)
    resposta = template("linha.html")
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta
"""


def _com_corpo_do_except(corpo):
    return f"""
@router.post("/{{obj_id}}/salvar")
async def post_salvar(obj_id: int):
    try:
        svc.salvar(obj_id)
    except ValueError as e:
{corpo}
    return resposta
"""


def test_toggle_com_toast_do_erro_guardado_nao_e_aviso(tmp_path, monkeypatch):
    assert _avisos(tmp_path, monkeypatch, TOGGLE) == []


def test_toggle_sem_toast_e_aviso(tmp_path, monkeypatch):
    conteudo = TOGGLE.replace("aplicar_toast(resposta, erro=erro)", "resposta.headers['X-Outro'] = '1'")
    assert len(_avisos(tmp_path, monkeypatch, conteudo)) == 1


def test_toggle_com_toast_de_outra_variavel_e_aviso(tmp_path, monkeypatch):
    conteudo = TOGGLE.replace("erro=erro)", "erro=outro)")
    assert len(_avisos(tmp_path, monkeypatch, conteudo)) == 1


def test_toast_em_outra_funcao_nao_vale(tmp_path, monkeypatch):
    conteudo = TOGGLE.replace(
        "    if erro:\n        aplicar_toast(resposta, erro=erro)\n",
        "\n\ndef outra(resposta, erro):\n    aplicar_toast(resposta, erro=erro)\n",
    )
    assert len(_avisos(tmp_path, monkeypatch, conteudo)) == 1


def test_guarda_que_nao_vem_da_excecao_e_aviso(tmp_path, monkeypatch):
    conteudo = TOGGLE.replace("erro = str(e)", "erro = str(outra)")
    assert len(_avisos(tmp_path, monkeypatch, conteudo)) == 1


def test_raise_errotela_no_except_nao_e_aviso(tmp_path, monkeypatch):
    corpo = '        raise ErroTela("Registro não encontrado", 404) from None'
    assert _avisos(tmp_path, monkeypatch, _com_corpo_do_except(corpo)) == []


def test_toast_de_erro_no_proprio_except_nao_e_aviso(tmp_path, monkeypatch):
    corpo = (
        '        resposta = template("linha.html")\n'
        "        aplicar_toast(resposta, erro=str(e))\n"
        "        return resposta"
    )
    assert _avisos(tmp_path, monkeypatch, _com_corpo_do_except(corpo)) == []


def test_status_da_recusa_no_except_nao_e_aviso(tmp_path, monkeypatch):
    corpo = "        return _tela(request, str(e), status_da_recusa(e))"
    assert _avisos(tmp_path, monkeypatch, _com_corpo_do_except(corpo)) == []


def test_except_pass_e_aviso(tmp_path, monkeypatch):
    assert len(_avisos(tmp_path, monkeypatch, _com_corpo_do_except("        pass"))) == 1


def test_noqa_continua_suprimindo(tmp_path, monkeypatch):
    conteudo = _com_corpo_do_except("        pass").replace(
        "except ValueError as e:", "except ValueError as e:  # noqa: BR6 — motivo"
    )
    assert _avisos(tmp_path, monkeypatch, conteudo) == []
