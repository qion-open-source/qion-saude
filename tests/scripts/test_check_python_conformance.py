import pytest

import scripts.check_python_conformance as cpc


def test_sem_violacao_retorna_zero(tmp_path, monkeypatch, capsys):
    (tmp_path / "ok.py").write_text("def soma(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    assert cpc.main() == 0


def test_import_nao_usado_retorna_diferente_de_zero(tmp_path, monkeypatch, capsys):
    codigo_ruim = "import os\n\n\ndef soma(a: int, b: int) -> int:\n    return a + b\n"
    (tmp_path / "ruim.py").write_text(codigo_ruim, encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    codigo = cpc.main()
    assert codigo != 0
    saida = capsys.readouterr()
    assert "F401" in saida.out


def test_ignorar_da_edicao_aceita_import_sem_uso_e_nome_indefinido(tmp_path, monkeypatch, capsys):
    codigo = "import os\n\n\ndef soma(a: int) -> int:\n    return a + b\n"
    (tmp_path / "meio.py").write_text(codigo, encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setenv("QION_RUFF_IGNORAR", "F401,F821")
    assert cpc.main() == 0


def test_ignorar_da_edicao_mantem_as_outras_regras(tmp_path, monkeypatch, capsys):
    (tmp_path / "ruim.py").write_text("def soma(a: int) -> int:\n    b = 1\n    return a\n", encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setenv("QION_RUFF_IGNORAR", "F401,F821")
    assert cpc.main() != 0
    assert "F841" in capsys.readouterr().out


@pytest.mark.parametrize("valor", ["", "F401;F821", "F401,--fix", "f401"])
def test_ignorar_invalido_ou_vazio_confere_tudo(tmp_path, monkeypatch, capsys, valor):
    (tmp_path / "ruim.py").write_text("import os\n", encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setenv("QION_RUFF_IGNORAR", valor)
    assert cpc.main() != 0
    assert "F401" in capsys.readouterr().out


def test_arquivo_fora_do_formatador_retorna_diferente_de_zero(tmp_path, monkeypatch, capsys):
    (tmp_path / "sem_formato.py").write_text("x = [1,2]\n", encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.delenv("QION_RUFF_IGNORAR", raising=False)
    assert cpc.main() != 0
    assert "sem_formato.py" in capsys.readouterr().out


def test_ignorar_da_edicao_nao_confere_o_formatador(tmp_path, monkeypatch, capsys):
    (tmp_path / "sem_formato.py").write_text("x = [1,2]\n", encoding="utf-8")
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setenv("QION_RUFF_IGNORAR", "F401,F821")
    assert cpc.main() == 0
