import hashlib
import importlib.util
import re
from pathlib import Path

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "codigo_primeiro_acesso.py"


def _modulo():
    spec = importlib.util.spec_from_file_location("codigo_primeiro_acesso_teste", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_gerar_devolve_codigo_em_4_grupos_e_hash_do_codigo_normalizado():
    codigo, hash_codigo = _modulo().gerar()

    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{4}(-[A-HJ-NP-Z2-9]{4}){3}", codigo)
    assert hash_codigo == hashlib.sha256(codigo.replace("-", "").encode("utf-8")).hexdigest()


def test_gerar_nao_repete_codigo():
    modulo = _modulo()

    assert len({modulo.gerar()[0] for _ in range(50)}) == 50


def test_calcular_hash_ignora_hifen_espaco_e_caixa():
    modulo = _modulo()

    assert modulo.calcular_hash(" abcd-efgh jkmn-p234 ") == modulo.calcular_hash("ABCDEFGHJKMNP234")


def test_main_mostra_codigo_e_linha_do_env_com_o_hash(capsys):
    modulo = _modulo()

    assert modulo.main() == 0

    saida = capsys.readouterr().out
    codigo = re.search(r"Código de primeiro acesso.*: (\S+)$", saida, re.MULTILINE).group(1)
    assert f"QUION_PRIMEIRO_ACESSO_HASH={modulo.calcular_hash(codigo)}\n" in saida
