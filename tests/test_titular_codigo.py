import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TITULAR = "C S VALERIO & CIA"
LICENCAS_PROPRIAS = {"AGPL-3.0-or-later", "CC-BY-SA-4.0", "LicenseRef-QiON-Marca"}


def test_notice_traz_a_empresa_como_titular():
    linhas = (RAIZ / "NOTICE").read_text(encoding="utf-8").splitlines()

    assert linhas[1] == f"Copyright (C) 2026 {TITULAR}"


def test_reuse_traz_a_empresa_nas_anotacoes_proprias():
    with (RAIZ / "REUSE.toml").open("rb") as f:
        anotacoes = tomllib.load(f)["annotations"]
    proprias = [a for a in anotacoes if a["SPDX-License-Identifier"] in LICENCAS_PROPRIAS]

    assert len(proprias) == 3
    assert {a["SPDX-FileCopyrightText"] for a in proprias} == {f"2026 {TITULAR}"}


def test_readme_mostra_autor_e_titular():
    cabecalho = (RAIZ / "README.md").read_text(encoding="utf-8").splitlines()[:6]

    assert "**Autor:** Augusto César Almeida Modesto" in cabecalho
    assert f"**Titular dos direitos:** {TITULAR}" in cabecalho
