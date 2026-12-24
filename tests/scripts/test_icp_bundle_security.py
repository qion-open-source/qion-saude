import argparse

import pytest

from scripts.icp_bundle import ICPBundleError, _check_url_security, cmd_build, cmd_deploy


def _ns_build(**kwargs) -> argparse.Namespace:
    defaults = {
        "from_dir": None,
        "from_archive": None,
        "url": None,
        "out": None,
        "skip_hash_check": False,
    }
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _ns_deploy(**kwargs) -> argparse.Namespace:
    defaults = {
        "from_dir": None,
        "from_archive": None,
        "url": None,
        "out": None,
        "skip_hash_check": False,
    }
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


# ── _check_url_security ────────────────────────────────────────────────────────


def test_http_rejeitado():
    with pytest.raises(ICPBundleError, match="HTTPS"):
        _check_url_security("http://www.gov.br/arquivo.zip")


def test_dominio_invalido_rejeitado():
    with pytest.raises(ICPBundleError, match="Domínio"):
        _check_url_security("https://evil.com/arquivo.zip")


def test_dominio_similar_gov_br_rejeitado():
    # "fakegov.br" não termina com ".gov.br"
    with pytest.raises(ICPBundleError, match="Domínio"):
        _check_url_security("https://fakegov.br/arquivo.zip")


def test_www_gov_br_aceito():
    _check_url_security("https://www.gov.br/arquivo.zip")  # não deve levantar


def test_acraiz_icpbrasil_aceito():
    _check_url_security("https://acraiz.icpbrasil.gov.br/cadeia.zip")


def test_iti_gov_br_aceito():
    _check_url_security("https://iti.gov.br/arquivo.zip")


def test_subdominio_gov_br_aceito():
    _check_url_security("https://repositorio.iti.gov.br/cadeia.zip")


# ── cmd_build com URL inválida ────────────────────────────────────────────────


def test_build_url_http_falha(tmp_path, monkeypatch):
    monkeypatch.delenv("QUION_ICP_CHAIN_URL", raising=False)
    out = tmp_path / "b.pem"
    rc = cmd_build(_ns_build(url="http://www.gov.br/fake.zip", out=str(out)))
    assert rc != 0


def test_build_url_dominio_invalido_falha(tmp_path):
    out = tmp_path / "b.pem"
    rc = cmd_build(_ns_build(url="https://evil.com/fake.zip", out=str(out)))
    assert rc != 0


# ── cmd_deploy com URL inválida ───────────────────────────────────────────────


def test_deploy_url_http_falha(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)
    monkeypatch.delenv("QUION_ICP_CHAIN_URL", raising=False)
    out = tmp_path / "b.pem"
    rc = cmd_deploy(_ns_deploy(url="http://www.gov.br/fake.zip", out=str(out)))
    assert rc != 0


def test_deploy_url_dominio_invalido_falha(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)
    out = tmp_path / "b.pem"
    rc = cmd_deploy(_ns_deploy(url="https://evil.com/fake.zip", out=str(out)))
    assert rc != 0
