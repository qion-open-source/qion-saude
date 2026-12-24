# Item 25.6 (F8a-03): a página offline monta HTML com dado do cache (vindo de CSV importado, por exemplo); todo
# texto variável passa por escapeHtml, e só valores calculados pela própria página entram sem ele.
# Item 19.184: a conferência lê o código, não só o começo de cada ${...}. Texto fixo e escapeHtml(...) viram '', e o que
# sobra em cada ${...}, em cada innerHTML e em cada return tem de estar nas listas abaixo. Mudou a montagem do HTML:
# conferir que nenhum dado entra sem escapeHtml e só então acrescentar a forma nova.
import re
from pathlib import Path

import pytest

_OFFLINE = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "pages" / "offline.js"
_ASPAS = re.compile(r""""(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*'""")
_ESCAPE = "QiON.Format.escapeHtml("
_EXPRESSAO = re.compile(r"\.innerHTML\s*\+?=(?!=)|\breturn\b")
_GRAVA_INNERHTML = re.compile(r"\.innerHTML\s*\+?=(?!=)")
_OUTRAS_ENTRADAS_DE_HTML = re.compile(
    r"outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|DOMParser|srcdoc|setHTMLUnsafe"
)
_INTERPOLACAO_PERMITIDA = {
    "''",
    "fmtHora(a.data_hora_inicio)",
    "fmtHora(a.data_hora_fim)",
    "label",
    "pacientes.length - 20",
}
_EXPRESSAO_PERMITIDA = {
    "",
    "''",
    "new Date(iso).toLocaleTimeString('', { hour: '', minute: '' })",
    "agenda.map(a => '' + statusBadge(a.status) + '').join('')",
    "lista.map(p => '').join('')",
}
_HTML_CRU = {
    "soma": "el.innerHTML = '<p>' + p.nome;",
    "dado_direto": "el.innerHTML = p.nome;",
    "acrescimo": "el.innerHTML += p.nome;",
    "escape_mais_dado": "el.innerHTML = `<p>${QiON.Format.escapeHtml(x) + y}</p>`;",
    "chave_aninhada": "el.innerHTML = `<p>${monta({ a: 1 }, p.nome)}</p>`;",
    "crase_dentro_de_crase": "el.innerHTML = `<p>${`<b>${p.nome}</b>`}</p>`;",
    "funcao_que_devolve_html": "function linha(p) { return '<p>' + p.nome + '</p>'; }",
    "nome_entre_colchetes": "el['innerHTML'] = p.nome;",
    "outra_entrada": "el.insertAdjacentHTML('beforeend', p.nome);",
}


def _texto():
    return _OFFLINE.read_text(encoding="utf-8")


def _ler_codigo(texto, i, interpolacoes, dentro_de_crase=False):
    saida, chaves = "", 0
    while i < len(texto):
        if texto.startswith("//", i):
            i = texto.find("\n", i) if "\n" in texto[i:] else len(texto)
        elif texto.startswith("/*", i):
            i = texto.index("*/", i) + 2
        elif texto[i] in "'\"":
            i = _ASPAS.match(texto, i).end()
            saida += "''"
        elif texto[i] == "`":
            i = _ler_crase(texto, i + 1, interpolacoes)
            saida += "''"
        elif texto[i] == "}" and dentro_de_crase and chaves == 0:
            break
        else:
            chaves += (texto[i] == "{") - (texto[i] == "}")
            saida += texto[i]
            i += 1
    return saida, i


def _ler_crase(texto, i, interpolacoes):
    while texto[i] != "`":
        if texto.startswith("${", i):
            codigo, i = _ler_codigo(texto, i + 2, interpolacoes, dentro_de_crase=True)
            interpolacoes.append(_resumir(codigo))
            i += 1
        else:
            i += 2 if texto[i] == "\\" else 1
    return i + 1


def _ate_o_fim(codigo, i):
    nivel, inicio = 0, i
    while i < len(codigo) and not (codigo[i] == ";" and nivel == 0):
        nivel += (codigo[i] in "([{") - (codigo[i] in ")]}")
        if nivel < 0:
            break
        i += 1
    return codigo[inicio:i], i


def _resumir(codigo):
    while _ESCAPE in codigo:
        antes, _, resto = codigo.partition(_ESCAPE)
        _, fim = _ate_o_fim(resto, 0)
        codigo = f"{antes}''{resto[fim + 1 :]}"
    codigo = re.sub(r"\s+\)", ")", " ".join(codigo.split()))
    while "'' + ''" in codigo:
        codigo = codigo.replace("'' + ''", "''")
    return codigo


def _html_cru(texto):
    interpolacoes = []
    codigo, _ = _ler_codigo(texto, 0, interpolacoes)
    expressoes = [_resumir(_ate_o_fim(codigo, m.end())[0]) for m in _EXPRESSAO.finditer(codigo)]
    achados = [f"${{{e}}}" for e in interpolacoes if e not in _INTERPOLACAO_PERMITIDA]
    achados += [e for e in expressoes if e not in _EXPRESSAO_PERMITIDA]
    achados += _OUTRAS_ENTRADAS_DE_HTML.findall(texto)
    if texto.count("innerHTML") != len(_GRAVA_INNERHTML.findall(codigo)):
        achados.append("innerHTML fora da forma elemento.innerHTML = ...")
    return achados


def test_offline_so_monta_html_com_texto_escapado_ou_calculado_pela_pagina():
    assert _html_cru(_texto()) == []


@pytest.mark.parametrize("trecho", _HTML_CRU.values(), ids=_HTML_CRU)
def test_html_cru_e_acusado_em_qualquer_forma(trecho):
    assert _html_cru(trecho) != []


def test_html_escapado_nao_e_acusado():
    trecho = "el.innerHTML = `<p>${QiON.Format.escapeHtml(monta({ a: (1) }, `${label}`))}</p>` + '<br>'; // p.nome"
    assert _html_cru(trecho) == []


def test_rotulo_do_status_e_escapado_antes_de_entrar_no_html():
    assert "const label = QiON.Format.escapeHtml(STATUS_LABELS[s] || s);" in _texto()
