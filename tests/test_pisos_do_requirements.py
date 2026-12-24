import re
from pathlib import Path

import pytest
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

# O deploy só reinstala as dependências com requirements_changed, e o pip mantém a versão já instalada que ainda
# satisfaz o piso: um piso abaixo do que o código e os testes usam só quebra no servidor (achado da PR #388).
_PISOS = {
    "cryptography": ("43.0.3", "a que o pyhanko 0.32.0 pede (item 19.179)"),
    "fastapi": ("0.137.2", "iter_route_contexts dos guardas de rota e o Starlette com o 206 do FileResponse"),
    "nh3": ("0.3.0", "filter_style_properties de limpar_html_rico"),
    "pillow": ("13.0.0", "a primeira sem as falhas conhecidas na leitura de imagem (item 25.4)"),
    "pyhanko": ("0.32.0", "SimpleSigner.load_pkcs12_data de carregar_signer_a1 (item 19.179)"),
    "pyhanko-certvalidator": ("0.29.0", "a que o pyhanko 0.32.0 pede (item 19.179)"),
    "pytest-asyncio": ("1.3.0", "a primeira que o pip instala com o pytest 9; as anteriores param a coleta"),
    "weasyprint": ("70.0", "a primeira com as correções do url_fetcher e sem imagem EPS (item 25.4)"),
}
_REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"
_OPERADORES = (">=", ">", "==", "~=")


# Item 19.153: linha de opção do pip (-r, --hash na linha seguinte) fica de fora, o comentário só começa no # depois de
# espaço (URL com #egg= fica inteira) e linha ou versão que a guarda não lê para o teste dizendo qual é.
# Item 19.154: a \ no meio do requisito (nome numa linha, versão na outra) o pip aceita e a guarda recusa, de propósito.
def _requisitos(texto=None):
    if texto is None:
        texto = _REQUIREMENTS.read_text(encoding="utf-8")
    requisitos = []
    for numero, bruta in enumerate(texto.splitlines(), start=1):
        linha = re.split(r"\s#", bruta, maxsplit=1)[0]
        linha = re.split(r"\s--", linha, maxsplit=1)[0].strip().removesuffix("\\").strip()
        if not linha or linha.startswith(("#", "-")):
            continue
        try:
            requisito = Requirement(linha)
            menores = [
                Version(spec.version.removesuffix(".*")) for spec in requisito.specifier if spec.operator in _OPERADORES
            ]
        except (InvalidRequirement, InvalidVersion) as erro:
            pytest.fail(f"requirements.txt:{numero}: a guarda não lê {linha!r}: {erro}")
        requisitos.append((canonicalize_name(requisito.name), menores))
    return requisitos


@pytest.mark.parametrize("pacote", sorted(_PISOS))
def test_requirements_nao_aceita_versao_abaixo_do_piso(pacote):
    piso, motivo = _PISOS[pacote]
    do_pacote = [menores for nome, menores in _requisitos() if nome == pacote]
    assert len(do_pacote) == 1, f"{pacote}: esperada 1 linha no requirements.txt, achadas {len(do_pacote)}"
    menores = do_pacote[0]
    assert menores and max(menores) >= Version(piso), f"{pacote} precisa de >={piso}: {motivo}"


# Item 19.188: nada em app/, scripts/ ou deploy/ usa o psutil; só o pytest-xdist, para contar os núcleos do -n auto.
def test_psutil_fica_so_no_desenvolvimento_com_pacote_para_o_python_312():
    assert [nome for nome, _ in _requisitos() if nome == "psutil"] == []
    do_dev = _requisitos(_REQUIREMENTS.with_name("requirements-dev.txt").read_text(encoding="utf-8"))
    menores = [m for nome, m in do_dev if nome == "psutil"]
    assert len(menores) == 1 and max(menores[0]) >= Version("5.9.4")


# Item 19.153: formas que o pip aceita e que a guarda tem de ler sem erro solto.
def test_guarda_le_opcoes_do_pip_hash_curinga_e_url_com_cerquilha():
    texto = (
        "-r requirements-dev.txt\n"
        "--index-url https://pypi.org/simple\n"
        "fastapi==0.137.* \\\n"
        "    --hash=sha256:abc\n"
        "nh3>=0.3.0 --hash=sha256:def  # comentário\n"
        "# linha inteira de comentário\n"
        "pacote @ https://exemplo.invalid/pacote.zip#egg=pacote\n"
    )

    assert _requisitos(texto) == [("fastapi", [Version("0.137")]), ("nh3", [Version("0.3.0")]), ("pacote", [])]


@pytest.mark.parametrize("linha", ["fastapi>=", "fastapi==0.137.x.*"], ids=["sem-versao", "curinga-invalido"])
def test_guarda_diz_a_linha_que_nao_le(linha):
    with pytest.raises(pytest.fail.Exception, match="requirements.txt:2: a guarda não lê"):
        _requisitos(f"nh3>=0.3.0\n{linha}\n")
