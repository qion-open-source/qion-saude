from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

import scripts.check_claude_memory_freshness as frescor
import scripts.check_claude_memory_pendencias as pendencias

_MODULOS = pytest.mark.parametrize("modulo", [frescor, pendencias], ids=["frescor", "pendencias"])


@_MODULOS
@pytest.mark.parametrize(
    "raiz, nome",
    [
        (PureWindowsPath("C:/Dev/qion"), "c--Dev-qion"),
        (PurePosixPath("/home/ana/qion-saude"), "-home-ana-qion-saude"),
    ],
    ids=["windows", "linux"],
)
def test_pasta_da_memoria_sai_do_caminho_do_repositorio(modulo, raiz, nome):
    assert modulo._pasta_da_memoria(raiz) == Path.home() / ".claude" / "projects" / nome / "memory"


@_MODULOS
def test_padrao_e_a_pasta_do_repositorio_em_que_o_script_esta(modulo):
    raiz = Path(modulo.__file__).resolve().parent.parent

    assert modulo._DEFAULT_MEMORY_DIR == modulo._pasta_da_memoria(raiz)
