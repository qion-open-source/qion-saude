import sys
from collections import defaultdict
from pathlib import Path

import pytest

_RAIZ = Path(__file__).resolve().parents[2]
_ESPECIFICACAO = """
| P1 | Busca | Comportamento | Fonte | — |
| P2 | Vazia | Comportamento | Fonte | — |
| `SRV` | Serviços | `servicos.py` | `servicos/` | CRUD simples |
| `AUD` | Auditoria | (parte) | `identity/` | Só administrador |
| J1 | Jornada | Módulos | Riscos |
| 1 | `SRV` | Cadastros |
| contínuo | `AUD`, viewport | Em toda onda |
"""


def _caso(caso_id, extra="", **campos):
    valores = {
        "titulo": "Nome do caso",
        "papeis": "[administrador]",
        "ambiente": "qualquer",
        "viewport": "ambos",
        "regra": "[docs/regra.md §1]",
        "pre_condicoes": "[Nenhuma.]",
        "passos": "[Abra a tela.]",
        "esperado": "[A tela abre.]",
        "criticidade": "media",
        "automatizavel": "true",
        **campos,
    }
    linhas = [f"  - id: {caso_id}"] + [f"    {campo}: {valor}" for campo, valor in valores.items() if valor is not None]
    return "\n".join(linhas) + extra + "\n"


def _catalogo():
    return {
        "P.yml": "modulo: P\ncasos:\n" + _caso("P1", modulos="[SRV, AUD]") + _caso("P2", modulos="[SRV]"),
        "SRV.yml": "modulo: SRV\nonda: 1\ncasos:\n" + _caso("SRV-01") + _caso("SRV-02"),
        "AUD.yml": "modulo: AUD\nonda: continuo\ncasos:\n" + _caso("AUD-01"),
        "J.yml": "modulo: J\nonda: 7\ncasos:\n" + _caso("J1"),
    }


def _rodar(monkeypatch, tmp_path, arquivos, especificacao=_ESPECIFICACAO):
    import scripts.check_casos_conformance as ccc

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "regra.md").write_text("regra", encoding="utf-8")
    (tmp_path / "docs" / "especificacao_testes_manuais_qion.md").write_text(especificacao, encoding="utf-8")
    (tmp_path / "tests" / "manual").mkdir(parents=True)
    for nome, texto in arquivos.items():
        (tmp_path / "tests" / "manual" / nome).write_text(texto, encoding="utf-8")
    achados = defaultdict(list)
    monkeypatch.setattr(ccc, "ROOT", tmp_path)
    monkeypatch.setattr(ccc, "violations", achados)
    monkeypatch.setattr(sys, "argv", ["check_casos_conformance.py", "--summary"])
    codigo = ccc.main()
    assert codigo == (1 if any(achados.values()) else 0)
    return {regra: itens for regra, itens in achados.items() if itens}


def test_catalogo_igual_a_especificacao_passa(monkeypatch, tmp_path):
    assert _rodar(monkeypatch, tmp_path, _catalogo()) == {}


@pytest.mark.parametrize(
    "campos,trecho",
    [
        ({"titulo": None}, "campo que falta: titulo"),
        ({"resultado": "passou"}, "campo que sobra: resultado"),
        ({"modulos": "[SRV]"}, "campo que sobra: modulos"),
        ({"titulo": "''"}, "valor não aceito em titulo"),
        ({"titulo": '"Nome\\npartido"'}, "valor não aceito em titulo"),
        ({"titulo": '"Nome do caso\\n"'}, "valor não aceito em titulo"),
        ({"papeis": "[gerente]"}, "valor não aceito em papeis"),
        ({"papeis": "[colaborador, colaborador]"}, "valor não aceito em papeis"),
        ({"ambiente": "ambos"}, "valor não aceito em ambiente"),
        ({"viewport": "[celular]"}, "valor não aceito em viewport"),
        ({"criticidade": "critica"}, "valor não aceito em criticidade"),
        ({"automatizavel": "sim"}, "valor não aceito em automatizavel"),
        ({"passos": "Abra a tela."}, "valor não aceito em passos"),
        ({"esperado": "[]"}, "valor não aceito em esperado"),
        ({"esperado": "[A tela: abre]"}, "valor não aceito em esperado"),
    ],
    ids=lambda valor: next(iter(valor)) if isinstance(valor, dict) else "",
)
def test_ct1_campo_que_falta_sobra_ou_tem_valor_fora_da_lista(monkeypatch, tmp_path, campos, trecho):
    arquivos = _catalogo()
    arquivos["SRV.yml"] = "modulo: SRV\nonda: 1\ncasos:\n" + _caso("SRV-01") + _caso("SRV-02", **campos)
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert list(achados) == ["CT1"]
    [(caminho, linha, texto)] = achados["CT1"]
    assert caminho == "tests/manual/SRV.yml"
    assert arquivos["SRV.yml"].splitlines()[linha - 1] == "  - id: SRV-02"
    assert trecho in texto


@pytest.mark.parametrize(
    "texto",
    ["casos: [", "casos: []", "- solto", "", "modulo: SRV\nonda: 1\n"],
    ids=["yaml-quebrado", "lista-vazia", "sem-chaves", "vazio", "sem-casos"],
)
def test_ct1_arquivo_que_nao_abre_ou_sem_caso(monkeypatch, tmp_path, texto):
    achados = _rodar(monkeypatch, tmp_path, {**_catalogo(), "SRV.yml": texto})
    assert len(achados["CT1"]) == 1
    assert any("módulo SRV não está em tests/manual/" in item[2] for item in achados["CT3"])


def test_ct1_modulo_repetido_no_padrao(monkeypatch, tmp_path):
    arquivos = _catalogo()
    arquivos["P.yml"] = arquivos["P.yml"].replace("modulos: [SRV, AUD]", "modulos: [SRV, SRV]")
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert list(achados) == ["CT1"]
    assert "P1: valor não aceito em modulos" in achados["CT1"][0][2]


@pytest.mark.parametrize(
    "escrito", ['"SRV-02"', "'SRV-02'", "SRV-02  # nota"], ids=["aspas", "apostrofo", "comentario"]
)
def test_aviso_aponta_a_linha_do_caso_com_qualquer_escrita_do_id(monkeypatch, tmp_path, escrito):
    arquivos = _catalogo()
    arquivos["SRV.yml"] = "modulo: SRV\nonda: 1\ncasos:\n" + _caso("SRV-01") + _caso(escrito, ambiente="ambos")
    [(_, linha, texto)] = _rodar(monkeypatch, tmp_path, arquivos)["CT1"]
    assert arquivos["SRV.yml"].splitlines()[linha - 1] == f"  - id: {escrito}"
    assert texto.startswith("SRV-02: ")


def test_ct1_campo_do_arquivo(monkeypatch, tmp_path):
    arquivos = _catalogo()
    arquivos["P.yml"] = arquivos["P.yml"].replace("modulo: P\n", "modulo: P\nonda: 1\n")
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert [item[2] for item in achados["CT1"]] == ["campo do arquivo que sobra: onda"]


@pytest.mark.parametrize(
    "caso_id,trecho",
    [("SRV-1", "fora do padrão"), ("AUD-02", "fora do padrão"), ("SRV-01", "ID repetido")],
    ids=["um-digito", "outro-modulo", "repetido"],
)
def test_ct2_id(monkeypatch, tmp_path, caso_id, trecho):
    arquivos = _catalogo()
    arquivos["SRV.yml"] += _caso(caso_id)
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert list(achados) == ["CT2"]
    assert trecho in achados["CT2"][0][2]


def test_ct2_nome_do_arquivo_e_o_do_modulo(monkeypatch, tmp_path):
    arquivos = _catalogo()
    arquivos["SRV.yml"] = arquivos["SRV.yml"].replace("modulo: SRV", "modulo: AUD")
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert [item[2] for item in achados["CT2"]] == ["o arquivo do módulo AUD se chama AUD.yml"]


@pytest.mark.parametrize(
    "antes,depois,trecho",
    [
        ("| P2 |", "| P3 |", "P2 não está na especificação"),
        ("| P2 |", "| P3 |", "P3 não está no catálogo"),
        ("| J1 |", "| J2 |", "J2 não está no catálogo"),
        ("| `AUD` | Auditoria", "| `XYZ` | Auditoria", "módulo XYZ não está em tests/manual/"),
        ("| `AUD` | Auditoria", "| `XYZ` | Auditoria", "módulo AUD não está na §3.2"),
        ("| `AUD` | Auditoria", "| `XYZ` | Auditoria", "P1: módulo AUD não existe"),
        ("| 1 | `SRV`", "| 2 | `SRV`", "onda 1 no arquivo e 2 na §5"),
        ("| contínuo | `AUD`", "| 3 | `AUD`", "onda continuo no arquivo e 3 na §5"),
    ],
    ids=[
        "padrao-a-mais",
        "padrao-sem-caso",
        "jornada-sem-caso",
        "modulo-sem-arquivo",
        "arquivo-sem-modulo",
        "padrao-em-modulo-inexistente",
        "onda-errada",
        "continuo-errado",
    ],
)
def test_ct3_catalogo_diferente_da_especificacao(monkeypatch, tmp_path, antes, depois, trecho):
    assert antes in _ESPECIFICACAO
    achados = _rodar(monkeypatch, tmp_path, _catalogo(), _ESPECIFICACAO.replace(antes, depois))
    assert list(achados) == ["CT3"]
    assert any(trecho in item[2] for item in achados["CT3"])


def test_ct3_pasta_vazia_ou_especificacao_sem_tabela_nao_passa(monkeypatch, tmp_path):
    achados = _rodar(monkeypatch, tmp_path, {}, "# Especificação sem tabela\n")
    textos = " ".join(item[2] for item in achados["CT3"])
    assert "nenhum P achado" in textos and "nenhum J achado" in textos and "nenhum módulo achado" in textos


def test_ct4_regra_que_aponta_arquivo_que_nao_existe(monkeypatch, tmp_path):
    arquivos = _catalogo()
    arquivos["SRV.yml"] += _caso("SRV-03", regra="[docs/regra.md, docs/sumiu.md §2]")
    achados = _rodar(monkeypatch, tmp_path, arquivos)
    assert [item[2] for item in achados["CT4"]] == ["SRV-03: docs/sumiu.md não existe"]
    assert list(achados) == ["CT4"]


def test_catalogo_real_esta_conforme():
    import scripts._catalogo_testes as catalogo

    texto = catalogo.texto_da_especificacao(_RAIZ)
    assert len(catalogo.padroes(texto)) == 27
    assert len(catalogo.jornadas(texto)) == 10
    assert set(catalogo.ondas(texto)) == set(catalogo.modulos(texto))
    assert {path.stem for path in catalogo.arquivos(_RAIZ)} == {"P", "J", *catalogo.modulos(texto)}
