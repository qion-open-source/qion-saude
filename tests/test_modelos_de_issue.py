import re
from pathlib import Path

import pytest
import yaml

_RAIZ = Path(__file__).resolve().parents[1]
_PASTA = _RAIZ / ".github" / "ISSUE_TEMPLATE"
_FORMULARIOS = ("defeito", "melhoria", "resultado-ciclo")
_PUBLICO = "https://github.com/qion-open-source/qion-saude"
# Item 6.10: a palavra fecha também com dois-pontos e com o repositório antes do #; GH- e o endereço, por segurança.
_FECHA_SOZINHO = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s*"
    r"(?:(?:[\w.-]+/[\w.-]+)?#|GH-|https?://\S+/(?:issues|pull)/)",
    re.IGNORECASE,
)


def _ler(nome):
    caminho = _PASTA / f"{nome}.yml"
    assert caminho.is_file(), caminho
    return yaml.safe_load(caminho.read_text(encoding="utf-8"))


def _campos(nome):
    return {campo["id"]: campo for campo in _ler(nome)["body"] if campo["type"] != "markdown"}


def _modulos_da_especificacao():
    texto = (_RAIZ / "docs" / "especificacao_testes_manuais_qion.md").read_text(encoding="utf-8")
    linhas = re.findall(r"^\| `([A-Z]{3})` \| ([^|]+) \| [^|]* \| [^|]* \| .*$", texto, re.MULTILINE)
    return [f"{prefixo} — {area}" for prefixo, area in linhas]


@pytest.mark.parametrize("nome", _FORMULARIOS)
def test_formulario_tem_o_que_o_github_exige(nome):
    formulario = _ler(nome)
    assert formulario["name"] and formulario["description"]
    ids = [campo["id"] for campo in formulario["body"] if campo["type"] != "markdown"]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z0-9_-]+", campo_id) for campo_id in ids)
    rotulos = [campo["attributes"]["label"] for campo in formulario["body"] if campo["type"] != "markdown"]
    assert len(rotulos) == len(set(rotulos))
    for campo in formulario["body"]:
        assert campo["type"] in {"markdown", "input", "textarea", "dropdown", "checkboxes"}
        if campo["type"] == "dropdown":
            opcoes = campo["attributes"]["options"]
            assert all(isinstance(opcao, str) for opcao in opcoes)
            assert len(opcoes) == len(set(opcoes))


@pytest.mark.parametrize("nome", _FORMULARIOS)
def test_rotulo_do_formulario_esta_na_tabela_do_protocolo(nome):
    protocolo = (_RAIZ / "docs" / "protocolo_gestao_defeitos_qion.md").read_text(encoding="utf-8")
    rotulos = set(re.findall(r"^\| `([^`]+)` \| `[0-9a-f]{6}` \|", protocolo, re.MULTILINE))
    assert set(_ler(nome)["labels"]) <= rotulos


@pytest.mark.parametrize("nome", _FORMULARIOS)
def test_formulario_exige_a_declaracao_de_que_nao_ha_dado_real(nome):
    opcao = _campos(nome)["sem-dado-real"]["attributes"]["options"][0]
    assert opcao["required"] is True
    assert "dado real" in opcao["label"]


def test_modulos_dos_formularios_sao_os_da_especificacao():
    modulos = _modulos_da_especificacao()
    assert modulos
    assert _campos("defeito")["modulo"]["attributes"]["options"] == modulos
    assert _campos("melhoria")["modulo"]["attributes"]["options"][:-1] == modulos


def test_defeito_exige_o_que_outra_pessoa_precisa_para_repetir():
    exigidos = {nome for nome, campo in _campos("defeito").items() if campo.get("validations", {}).get("required")}
    assert exigidos == {
        "modulo",
        "papel",
        "ambiente",
        "viewport",
        "versao",
        "passos",
        "esperado",
        "observado",
        "criticidade",
    }


def test_falha_de_seguranca_vai_para_o_aviso_privado():
    config = _ler("config")
    assert config["blank_issues_enabled"] is False
    assert [link["url"] for link in config["contact_links"]] == [f"{_PUBLICO}/security/advisories/new"]


def test_pull_request_cita_a_issue_sem_fechar_sozinho():
    modelo = _RAIZ / ".github" / "PULL_REQUEST_TEMPLATE.md"
    assert modelo.is_file()
    texto = re.sub(r"<!--.*?-->", "", modelo.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert "Refs #" in texto
    assert not _FECHA_SOZINHO.search(texto)


@pytest.mark.parametrize(
    "texto,fecha",
    [
        ("Closes #2", True),
        ("fixed #2", True),
        ("RESOLVES: #2", True),
        ("Closes dono/repo#2", True),
        ("Fixes: dono/repo#2", True),
        ("close GH-2", True),
        ("Resolve https://github.com/dono/repo/issues/2", True),
        ("Refs #2", False),
        ("Refs dono/repo#2", False),
        ("A Issue fecha à mão. Refs #2", False),
        ("prefix #2", False),
    ],
)
def test_guarda_reconhece_as_formas_que_fecham_a_issue(texto, fecha):
    assert bool(_FECHA_SOZINHO.search(texto)) is fecha
