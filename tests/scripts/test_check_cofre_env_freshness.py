import subprocess

import pytest

import scripts.check_cofre_env_freshness as ccef

_SEGREDO = "valor-secreto-nunca-impresso"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(ccef, "REPO", tmp_path)
    return tmp_path


def _gravar(repo, env_local: bytes, cofre: bytes) -> None:
    (repo / ".env").write_bytes(env_local)
    (repo / ".env.dev.enc").write_bytes(cofre)


_COFRE = b"#ENC[x,type:comment]\nQUION_A=ENC[a]\nQUION_B=ENC[b]\nsops_mac=ENC[m]\nsops_version=3.9.0\n"


def test_nao_aplicavel_sem_env_local(repo, capsys):
    (repo / ".env.dev.enc").write_bytes(_COFRE)
    assert ccef.main([]) == 0
    assert "Não aplicável" in capsys.readouterr().out


def test_nomes_iguais_com_env_em_crlf_da_ok(repo, capsys):
    _gravar(repo, f"# Servidor\r\nQUION_A={_SEGREDO}\r\n\r\nQUION_B=2\r\n".encode(), _COFRE)
    assert ccef.main([]) == 0
    saida = capsys.readouterr().out
    assert "OK: cofre em dia com o .env local (nomes)" in saida
    assert "sops_" not in saida


def test_chave_so_no_env_local_gera_aviso_sem_imprimir_valor(repo, capsys):
    _gravar(repo, f"QUION_A=1\nQUION_B=2\nQUION_C_FERNET_KEY={_SEGREDO}\n".encode(), _COFRE)
    assert ccef.main([]) == 0
    saida = capsys.readouterr().out
    assert "AVISO" in saida
    assert "só no .env local: QUION_C_FERNET_KEY" in saida
    assert _SEGREDO not in saida


def test_chave_so_no_cofre_gera_aviso(repo, capsys):
    _gravar(repo, b"QUION_A=1\n", _COFRE)
    assert ccef.main([]) == 0
    assert "só no cofre: QUION_B" in capsys.readouterr().out


def test_valores_diferentes_listam_so_o_nome(repo, monkeypatch, capsys):
    _gravar(repo, f"QUION_A={_SEGREDO}\nQUION_B=2\n".encode(), _COFRE)
    monkeypatch.setattr(ccef, "_decifrar", lambda cofre: "QUION_A=outro\nQUION_B=2\n")
    assert ccef.main(["--valores"]) == 0
    saida = capsys.readouterr().out
    assert "valor diferente: QUION_A" in saida
    assert _SEGREDO not in saida
    assert "outro" not in saida


def test_valor_no_cofre_com_cr_final_tem_categoria_propria(repo, monkeypatch, capsys):
    _gravar(repo, b"QUION_A=1\r\nQUION_B=2\r\n", _COFRE)
    monkeypatch.setattr(ccef, "_decifrar", lambda cofre: "QUION_A=1\r\nQUION_B=2\r\n")
    assert ccef.main(["--valores"]) == 0
    saida = capsys.readouterr().out
    assert "valor no cofre com \\r no fim: QUION_A, QUION_B" in saida
    assert "valor diferente" not in saida


def test_valores_iguais_da_ok_de_nomes_e_valores(repo, monkeypatch, capsys):
    _gravar(repo, b"QUION_A=1\r\nQUION_B=2\r\n", _COFRE)
    monkeypatch.setattr(ccef, "_decifrar", lambda cofre: "QUION_A=1\nQUION_B=2\n")
    assert ccef.main(["--valores"]) == 0
    assert "OK: cofre em dia com o .env local (nomes e valores)" in capsys.readouterr().out


def test_decifrar_sem_chave_age_nao_chama_sops(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(tmp_path / "inexistente.key"))
    monkeypatch.setattr(ccef.subprocess, "run", lambda *a, **k: pytest.fail("sops não deveria rodar"))
    assert ccef._decifrar(tmp_path / ".env.dev.enc") is None
    assert "chave age não encontrada" in capsys.readouterr().out


def test_decifrar_sem_sops_no_path(tmp_path, monkeypatch, capsys):
    chave = tmp_path / "qion-env.key"
    chave.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(chave))

    def _sem_sops(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(ccef.subprocess, "run", _sem_sops)
    assert ccef._decifrar(tmp_path / ".env.dev.enc") is None
    assert "sops não encontrado" in capsys.readouterr().out


def test_decifrar_com_erro_do_sops_nao_imprime_stderr(tmp_path, monkeypatch, capsys):
    chave = tmp_path / "qion-env.key"
    chave.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(chave))
    falha = subprocess.CompletedProcess(args=[], returncode=128, stdout=b"", stderr=b"detalhe-interno")
    monkeypatch.setattr(ccef.subprocess, "run", lambda *a, **k: falha)
    assert ccef._decifrar(tmp_path / ".env.dev.enc") is None
    saida = capsys.readouterr().out
    assert "código 128" in saida
    assert "detalhe-interno" not in saida


def test_decifrar_devolve_stdout_do_sops(tmp_path, monkeypatch):
    chave = tmp_path / "qion-env.key"
    chave.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(chave))
    ok = subprocess.CompletedProcess(args=[], returncode=0, stdout=b"QUION_A=1\n", stderr=b"")
    monkeypatch.setattr(ccef.subprocess, "run", lambda *a, **k: ok)
    assert ccef._decifrar(tmp_path / ".env.dev.enc") == "QUION_A=1\n"
