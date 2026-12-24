from pathlib import Path

_CSS = Path(__file__).resolve().parents[2] / "app" / "static" / "css" / "components.css"


def test_variante_larga_do_modal_vem_depois_da_base():
    linhas = _CSS.read_text(encoding="utf-8").splitlines()
    base = linhas.index(".modal-box {")
    larga = next(i for i, linha in enumerate(linhas) if linha.startswith(".modal-box-lg "))
    assert larga > base
