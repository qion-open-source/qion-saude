import pytest


def _carregar(monkeypatch, tmp_path):
    import scripts.check_deploy_conformance as cdc

    cdc.violations.clear()
    monkeypatch.setattr(cdc, "ROOT", tmp_path)
    return cdc


def _arquivo(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def test_certbot_em_deploy_e_violacao(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "deploy/x.sh", "#!/bin/sh\necho ok\ncertbot renew\n")

    cdc.check_dp1()

    assert cdc.violations["DP1"] == [("deploy/x.sh", 3, "certbot renew")]


def test_letsencrypt_em_runbook_conta_tres_grafias(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "docs/runbook_x.md", "letsencrypt\nLet's Encrypt\nLet’s Encrypt\n")

    cdc.check_dp1()

    assert len(cdc.violations["DP1"]) == 3


def test_certbot_em_workflow_e_violacao(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, ".github/workflows/x.yml", "run: certbot renew\n")

    cdc.check_dp1()

    assert len(cdc.violations["DP1"]) == 1


@pytest.mark.parametrize(
    "caminho",
    ["docs/archive/runbook_x.md", "docs/prompt_x.md", "tests/x.py", "CHANGELOG.md", "docs/manual_x.md"],
)
def test_historico_e_fora_de_escopo_nao_e_violacao(monkeypatch, tmp_path, caminho):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, caminho, "certbot\n")

    cdc.check_dp1()

    assert not cdc.violations["DP1"]


def test_arquivo_binario_em_deploy_nao_quebra(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    p = tmp_path / "deploy" / "x.bin"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"\xff\xfe\x00certbot\x80")

    cdc.check_dp1()

    assert not cdc.violations["DP1"]


def test_main_devolve_1_com_violacao_e_imprime_titulo(monkeypatch, tmp_path, capsys):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "deploy/x.sh", "certbot\n")
    monkeypatch.setattr(cdc.sys, "argv", ["check_deploy_conformance.py"])

    assert cdc.main() == 1
    assert "QiON - Relatorio de Conformidade Deploy/Certificados" in capsys.readouterr().out


def test_main_devolve_0_sem_violacao(monkeypatch, tmp_path, capsys):
    cdc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "deploy/x.sh", "echo ok\n")
    monkeypatch.setattr(cdc.sys, "argv", ["check_deploy_conformance.py"])

    assert cdc.main() == 0
    assert "QiON - Relatorio de Conformidade Deploy/Certificados" in capsys.readouterr().out


def _ls(*entradas):
    return "".join(f"{modo} {'0' * 40} 0\t{caminho}\0" for modo, caminho in entradas)


def test_dp2_sh_e_githooks_sem_execucao_sao_violacao(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    saida = _ls(("100644", "deploy/x.sh"), ("100644", ".githooks/pre-commit"), ("100755", "deploy/y.sh"))
    monkeypatch.setattr(cdc, "_ls_files_s", lambda: saida)

    cdc.check_dp2()

    assert cdc.violations["DP2"] == [
        ("deploy/x.sh", 1, "100644 deploy/x.sh"),
        (".githooks/pre-commit", 1, "100644 .githooks/pre-commit"),
    ]


def test_dp2_ignora_outros_arquivos_e_links(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    saida = _ls(("100644", "app/main.py"), ("100644", "docs/x.md"), ("120000", "deploy/link.sh"))
    monkeypatch.setattr(cdc, "_ls_files_s", lambda: saida)

    cdc.check_dp2()

    assert not cdc.violations["DP2"]


def test_dp2_sem_saida_do_git_nao_quebra(monkeypatch, tmp_path):
    cdc = _carregar(monkeypatch, tmp_path)
    monkeypatch.setattr(cdc, "_ls_files_s", lambda: "")

    cdc.check_dp2()

    assert not cdc.violations["DP2"]


def test_main_lista_a_regra_dp2(monkeypatch, tmp_path, capsys):
    cdc = _carregar(monkeypatch, tmp_path)
    monkeypatch.setattr(cdc.sys, "argv", ["check_deploy_conformance.py"])

    assert cdc.main() == 0
    assert "DP2 -- " in capsys.readouterr().out
