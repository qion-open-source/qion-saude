import os
import time
from datetime import date, timedelta

import pytest

import scripts.check_auditoria_estatica_freshness as caef


@pytest.fixture
def arquivo_morto(tmp_path, monkeypatch):
    pasta = tmp_path / "docs" / "archive"
    pasta.mkdir(parents=True)
    monkeypatch.setattr(caef, "REPO", tmp_path)
    monkeypatch.setattr(caef, "_ARCHIVE", pasta)
    return pasta


def _relatorio(pasta, versao, dias_atras):
    quando = date.today() - timedelta(days=dias_atras)
    caminho = pasta / f"relatorio_auditoria_estatica_360_{versao}.md"
    caminho.write_text(f"# Relatório\n\n**Data:** {quando.isoformat()}\n", encoding="utf-8")
    return caminho


def test_idade_vem_da_data_escrita_no_relatorio(arquivo_morto, capsys):
    _relatorio(arquivo_morto, "v1", 147)
    assert caef.main() == 0
    saida = capsys.readouterr().out
    assert "147 dia(s) atrás" in saida
    assert "AVISO: 147 dia(s)" in saida


def test_mais_recente_e_o_de_data_maior_e_nao_o_gravado_por_ultimo(arquivo_morto, capsys):
    novo = _relatorio(arquivo_morto, "v2", 10)
    _relatorio(arquivo_morto, "v1", 200)
    ontem = time.time() - 86400
    os.utime(novo, (ontem, ontem))
    assert caef.main() == 0
    saida = capsys.readouterr().out
    assert "relatorio_auditoria_estatica_360_v2.md" in saida
    assert "OK: dentro da janela de confiança (faltam 80 dia(s)" in saida


@pytest.mark.parametrize("linha", ["", "**Data:** 2026-13-45\n"], ids=["sem_data", "data_invalida"])
def test_relatorio_sem_data_que_se_leia_avisa(arquivo_morto, capsys, linha):
    (arquivo_morto / "relatorio_auditoria_estatica_360_v1.md").write_text(f"# Relatório\n{linha}", encoding="utf-8")
    assert caef.main() == 0
    assert "AVISO: sem a linha '**Data:** AAAA-MM-DD'" in capsys.readouterr().out


def test_sem_relatorio_segue_avisando(arquivo_morto, capsys):
    assert caef.main() == 0
    assert "nenhum relatório de auditoria 360° encontrado" in capsys.readouterr().out
