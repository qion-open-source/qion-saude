from pathlib import Path

# Item 24.135: a duplicação que a PR #374 deixou marcada com noqa (J13/J14) foi para módulos comuns.
_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
_MARCA = "extrair fica para outro prompt"


def test_js_sem_noqa_adiado_do_24_120():
    achados = [
        f"{arquivo.relative_to(_JS).as_posix()}:{numero}"
        for arquivo in sorted(_JS.rglob("*.js"))
        for numero, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), start=1)
        if _MARCA in linha
    ]
    assert achados == []
