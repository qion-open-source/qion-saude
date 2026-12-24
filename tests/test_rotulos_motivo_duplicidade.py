from pathlib import Path

import pytest

from app.jinja_filters import make_templates
from app.services.pessoas_duplicidade import ROTULOS_MOTIVO

_APP = Path(__file__).resolve().parent.parent / "app"


@pytest.mark.parametrize("template", ["pessoas/mesclar.html", "partials/pessoas/aviso_duplicidade.html"])
def test_templates_usam_os_rotulos_do_servico(template):
    texto = (_APP / "templates" / template).read_text(encoding="utf-8")

    assert "mesmo CPF" not in texto
    assert "ROTULOS_MOTIVO_DUPLICIDADE[m]" in texto


def test_rotulos_sao_global_do_jinja():
    assert make_templates().env.globals.get("ROTULOS_MOTIVO_DUPLICIDADE") == ROTULOS_MOTIVO


def test_js_tem_os_mesmos_rotulos_do_servico():
    texto = (_APP / "static" / "js" / "modules" / "cadastro-rapido-pessoa.js").read_text(encoding="utf-8")

    for chave, rotulo in ROTULOS_MOTIVO.items():
        assert f"{chave}: '{rotulo}'," in texto
