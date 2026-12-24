import re
from pathlib import Path

_JS = Path(__file__).parent.parent / "app" / "static" / "js"
# O sw.js monta a página de fora do ar, que aparece sem nenhum CSS carregado
_FORA = {"sw.js"}
_COR = re.compile(
    r"""(?<=['"`:\s])#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})(?![\w-])|\b(?:rgb|hsl)a?\(""", re.IGNORECASE
)


def _cores(texto: str) -> list[str]:
    return [m.group(0) for m in _COR.finditer(texto)]


def test_acha_cor_hexadecimal_rgb_e_hsl():
    assert _cores("a.style.color = '#fff'; b = `1px solid #86EFAC`; c = 'rgba(0,0,0,.1)'; d = \"hsl(1 2% 3%)\"") == [
        "#fff",
        "#86EFAC",
        "rgba(",
        "hsl(",
    ]


def test_seletor_de_id_nao_e_cor():
    assert _cores("document.querySelector('#busca'); $('#acao-1'); '#toast-dnd'; var_rgb(1)") == []


def test_js_das_telas_sem_cor_fixa():
    achados = [
        f"{arquivo.relative_to(_JS).as_posix()}:{numero}"
        for arquivo in sorted(_JS.rglob("*.js"))
        if arquivo.name not in _FORA
        for numero, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), start=1)
        if _cores(linha)
    ]
    assert achados == []
