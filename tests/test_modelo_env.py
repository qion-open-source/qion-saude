import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MODELO = RAIZ / ".env.example"
_LEITURA = re.compile(r'os\.(?:getenv|environ\.get)\(\s*"(QUION_[A-Z0-9_]+)"|os\.environ\[\s*"(QUION_[A-Z0-9_]+)"\s*\]')
_CHAVE_MODELO = re.compile(r"^(QUION_[A-Z0-9_]+)=", re.MULTILINE)
# QUION_TESTING só existe para a suíte (tests/conftest.py); não entra no modelo.
_SO_TESTE = {"QUION_TESTING"}


def _extrair_leituras(texto: str) -> set[str]:
    return {a or b for a, b in _LEITURA.findall(texto)}


def _variaveis_lidas() -> set[str]:
    lidas: set[str] = set()
    for pasta in ("app", "scripts"):
        for arquivo in (RAIZ / pasta).rglob("*.py"):
            lidas |= _extrair_leituras(arquivo.read_text(encoding="utf-8"))
    return lidas


def _chaves_modelo() -> set[str]:
    return set(_CHAVE_MODELO.findall(MODELO.read_text(encoding="utf-8")))


def test_extracao_reconhece_as_tres_formas_de_leitura():
    amostra = 'os.getenv("QUION_A", "")\nos.environ.get("QUION_B")\nos.environ["QUION_C"]\nx = "QUION_D"\n'

    assert _extrair_leituras(amostra) == {"QUION_A", "QUION_B", "QUION_C"}


def test_toda_variavel_lida_pelo_codigo_esta_no_modelo():
    faltando = _variaveis_lidas() - _SO_TESTE - _chaves_modelo()

    assert not faltando, f"lidas em app/ ou scripts/ e ausentes de .env.example: {sorted(faltando)}"


def test_toda_chave_do_modelo_tem_leitor_no_codigo():
    sem_leitor = _chaves_modelo() - _variaveis_lidas()

    assert not sem_leitor, f"chaves de .env.example sem leitura em app/ ou scripts/: {sorted(sem_leitor)}"


def test_env_example_e_o_unico_modelo_versionado():
    assert not (RAIZ / ".env.template").exists()
