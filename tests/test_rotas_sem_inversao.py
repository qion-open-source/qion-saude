import re
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

from app.main import app

_RAIZ = Path(__file__).resolve().parent.parent
_FUNCAO_TOGGLE = re.compile(r"^\s*(?:async\s+)?def\s+toggle_?\w*\s*\(")
_LIDO = r"\w+(?:\[[\"']\w+[\"']\]|\.get\([\"']\w+[\"']\))"
_FORMAS_QUE_INVERTEM = (
    re.compile(r"\bSET\s+\w+\s*=\s*NOT\s+\w+", re.IGNORECASE),
    re.compile(r"\bSET\s+(\w+)\s*=\s*(?:1\s*-\s*\1|\1\s*\^\s*1)\b", re.IGNORECASE),
    re.compile(r"\bSET\s+(\w+)\s*=\s*\(\s*\1\s*(?:=|==|<>|!=)\s*[01]\s*\)", re.IGNORECASE),
    re.compile(r"\bSET\s+(\w+)\s*=\s*(?:CASE\s+(?:WHEN\s+)?\1|IIF\s*\(\s*\1|NOT\s*\(\s*\1)\b", re.IGNORECASE),
    re.compile(rf"\b[01]\s+if\s+(?:not\s+)?{_LIDO}\s+else\s+[01]\b"),
    re.compile(rf"\b(?:int|bool)\(\s*not\s+{_LIDO}\s*\)|\b1\s*-\s*{_LIDO}"),
)

_INVERTEM = [
    '"UPDATE servicos SET ativo = NOT ativo WHERE id = ?"',
    '"UPDATE servicos SET ativo = 1 - ativo WHERE id = ?"',
    '"UPDATE servicos SET ativo = ativo ^ 1 WHERE id = ?"',
    '"UPDATE servicos SET ativo = (ativo = 0) WHERE id = ?"',
    '"UPDATE servicos SET ativo = CASE WHEN ativo = 1 THEN 0 ELSE 1 END WHERE id = ?"',
    '"UPDATE servicos SET ativo = CASE ativo WHEN 1 THEN 0 ELSE 1 END WHERE id = ?"',
    '"UPDATE servicos SET ativo = IIF(ativo, 0, 1) WHERE id = ?"',
    '"UPDATE servicos SET ativo = NOT(ativo) WHERE id = ?"',
    'novo = 0 if row["ativo"] else 1',
    "novo = 1 if not atual['ativo'] else 0",
    'novo = 0 if atual.get("ativo") else 1',
    'novo = int(not row["ativo"])',
    'novo = 1 - row["ativo"]',
]
_NAO_INVERTEM = [
    "valor = 1 if ativo else 0",
    '"UPDATE servicos SET ativo = ? WHERE id = ?"',
    '"UPDATE servicos SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?"',
    '"UPDATE estoque SET total = total - 1 WHERE id = ?"',
    'if not row["ativo"]:',
]


def _linhas(pasta):
    for arquivo in sorted((_RAIZ / "app" / pasta).rglob("*.py")):
        texto = arquivo.read_text(encoding="utf-8")
        for numero, linha in enumerate(texto.splitlines(), start=1):
            yield f"{arquivo.relative_to(_RAIZ).as_posix()}:{numero}", linha


def _inverte(linha):
    return any(forma.search(linha) for forma in _FORMAS_QUE_INVERTEM)


# O FastAPI guarda os routers incluídos fechados: percorrer app.routes direto não acharia nenhuma rota.
def test_nenhuma_rota_tem_toggle_no_caminho():
    rotas = sorted(rota.path for rota in iter_route_contexts(app.routes) if "toggle" in (rota.path or ""))
    assert rotas == []


def test_nenhum_servico_ou_repositorio_define_toggle():
    achados = [
        lugar
        for pasta in ("services", "repositories")
        for lugar, linha in _linhas(pasta)
        if _FUNCAO_TOGGLE.match(linha)
    ]
    assert achados == []


@pytest.mark.parametrize("linha", _INVERTEM)
def test_forma_que_inverte_e_reconhecida(linha):
    assert _inverte(linha)


@pytest.mark.parametrize("linha", _NAO_INVERTEM)
def test_valor_pedido_nao_e_confundido_com_inversao(linha):
    assert not _inverte(linha)


def test_nenhum_update_inverte_o_valor_da_coluna():
    achados = [lugar for lugar, linha in _linhas(".") if _inverte(linha)]
    assert achados == []
