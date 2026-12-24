from pathlib import Path

_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


def _ler(caminho: str) -> str:
    return (_JS / caminho).read_text(encoding="utf-8")


def test_selecionar_pessoa_sem_telefone_apaga_o_numero():
    texto = _ler("modules/mensageria-selecionar-pessoa.js")

    assert "if (numInput && telefone)" not in texto
    assert "if (numInput) numInput.value = telefone;" in texto
    assert "classList.toggle('hidden', !telefone)" in texto


def test_cadastro_rapido_sem_telefone_apaga_o_numero():
    texto = _ler("pages/mensageria-fila-form.js")

    assert "if (json.telefone) {" not in texto
    assert "if (numInput) numInput.value = json.telefone || '';" in texto
    assert "classList.toggle('hidden', !json.telefone)" in texto
