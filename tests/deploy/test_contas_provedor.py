import importlib.util
import subprocess
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "contas_provedor.py"
_spec = importlib.util.spec_from_file_location("contas_provedor", _MODULO_PATH)
contas_provedor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(contas_provedor)


def _run_falso(chamadas, returncode=0, stdout=b"", stderr=b""):
    def _run(cmd, **kwargs):
        chamadas.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)

    return _run


# --- diretorio_operacao ---------------------------------------------------------------------


def test_diretorio_operacao_usa_variavel_de_ambiente(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    assert contas_provedor.diretorio_operacao() == tmp_path


def test_diretorio_operacao_usa_pasta_irma_sem_variavel(monkeypatch, tmp_path):
    monkeypatch.delenv("QION_OPERACAO_DIR", raising=False)
    monkeypatch.setattr(contas_provedor, "_PROJ_PARENT", tmp_path)
    esperado = tmp_path / "qion-operacao"
    esperado.mkdir()
    assert contas_provedor.diretorio_operacao() == esperado


def test_diretorio_operacao_ausente_levanta_erro_com_instrucao(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path / "nao-existe"))
    with pytest.raises(contas_provedor.ContaError, match="qion-operacao"):
        contas_provedor.diretorio_operacao()


# --- validar_nome_conta / caminho_conta -----------------------------------------------------


@pytest.mark.parametrize("nome", ["exemplo", "outro-cliente", "a1", "cliente-2"])
def test_validar_nome_conta_aceita_nomes_validos(nome):
    contas_provedor.validar_nome_conta(nome)


@pytest.mark.parametrize("nome", ["", "A", "Cliente", "cliente_x", "-cliente", "c" * 42, "cliente!"])
def test_validar_nome_conta_rejeita_nomes_invalidos(nome):
    with pytest.raises(contas_provedor.ContaError):
        contas_provedor.validar_nome_conta(nome)


def test_caminho_conta_monta_caminho_esperado(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    assert contas_provedor.caminho_conta("exemplo") == tmp_path / "contas" / ".env.exemplo.enc"


def test_caminho_conta_nome_invalido_levanta_erro(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    with pytest.raises(contas_provedor.ContaError):
        contas_provedor.caminho_conta("Cliente Invalido")


# --- listar_contas ---------------------------------------------------------------------------


def test_listar_contas_ordenado(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    dir_contas = tmp_path / "contas"
    dir_contas.mkdir()
    for nome in ("zeta", "alfa", "beta"):
        (dir_contas / f".env.{nome}.enc").write_text("x")
    assert contas_provedor.listar_contas() == ["alfa", "beta", "zeta"]


def test_listar_contas_pasta_vazia_devolve_lista_vazia(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    (tmp_path / "contas").mkdir()
    assert contas_provedor.listar_contas() == []


def test_listar_contas_pasta_ausente_devolve_lista_vazia(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    assert contas_provedor.listar_contas() == []


# --- ler_cofre ---------------------------------------------------------------------------------


def test_ler_cofre_ignora_comentario_e_linha_vazia(monkeypatch, tmp_path):
    chamadas = []
    saida = b"# comentario\nPROVEDOR=vultr\n\nVULTR_API_KEY=abc123\n"
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=saida))
    caminho = tmp_path / ".env.teste.enc"

    resultado = contas_provedor.ler_cofre(caminho)

    assert resultado == {"PROVEDOR": "vultr", "VULTR_API_KEY": "abc123"}
    cmd, kwargs = chamadas[0]
    assert cmd == ["sops", "decrypt", "--input-type", "dotenv", "--output-type", "dotenv", str(caminho)]
    assert kwargs["capture_output"] is True


def test_ler_cofre_rejeita_valor_com_cr_sem_expor_valor(monkeypatch, tmp_path):
    chamadas = []
    saida = b"CHAVE_QUEBRADA=valor-secreto\r\n"
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=saida))

    with pytest.raises(contas_provedor.ContaError) as exc:
        contas_provedor.ler_cofre(tmp_path / ".env.teste.enc")

    assert "CHAVE_QUEBRADA" in str(exc.value)
    assert "valor-secreto" not in str(exc.value)


def test_ler_cofre_injeta_sops_age_key_file_so_no_env_do_subprocesso(monkeypatch, tmp_path):
    chamadas = []
    monkeypatch.delenv("SOPS_AGE_KEY_FILE", raising=False)
    (tmp_path / ".age").mkdir()
    chave_age = tmp_path / ".age" / "qion-env.key"
    chave_age.write_text("chave-falsa")
    monkeypatch.setattr(contas_provedor.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"PROVEDOR=vultr\n"))

    contas_provedor.ler_cofre(tmp_path / ".env.teste.enc")

    import os

    assert "SOPS_AGE_KEY_FILE" not in os.environ
    _cmd, kwargs = chamadas[0]
    assert kwargs["env"]["SOPS_AGE_KEY_FILE"] == str(chave_age)


def test_ler_cofre_respeita_sops_age_key_file_ja_definida(monkeypatch, tmp_path):
    chamadas = []
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", "/caminho/ja/definido")
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"PROVEDOR=vultr\n"))

    contas_provedor.ler_cofre(tmp_path / ".env.teste.enc")

    _cmd, kwargs = chamadas[0]
    assert kwargs["env"]["SOPS_AGE_KEY_FILE"] == "/caminho/ja/definido"


def test_ler_cofre_falha_do_sops_propaga_stderr_sem_valor(monkeypatch, tmp_path):
    chamadas = []
    stderr = b"Failed to get the data key required to decrypt the SOPS file."
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, returncode=1, stderr=stderr))

    with pytest.raises(contas_provedor.ContaError, match="data key"):
        contas_provedor.ler_cofre(tmp_path / ".env.ausente.enc")


# --- carregar_conta / carregar_cloudflare ------------------------------------------------------


def test_carregar_conta_vultr_ok(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    saida = b"PROVEDOR=vultr\nVULTR_API_KEY=abc123\n"
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=saida))

    dados = contas_provedor.carregar_conta("exemplo")
    assert dados["PROVEDOR"] == "vultr"
    assert dados["VULTR_API_KEY"] == "abc123"


def test_carregar_conta_digitalocean_ok(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    saida = b"PROVEDOR=digitalocean\nDIGITALOCEAN_TOKEN=xyz789\n"
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=saida))

    dados = contas_provedor.carregar_conta("exemplo")
    assert dados["PROVEDOR"] == "digitalocean"
    assert dados["DIGITALOCEAN_TOKEN"] == "xyz789"


def test_carregar_conta_provedor_ausente_levanta_erro(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"VULTR_API_KEY=abc\n"))

    with pytest.raises(contas_provedor.ContaError, match="PROVEDOR"):
        contas_provedor.carregar_conta("exemplo")


def test_carregar_conta_provedor_desconhecido_levanta_erro(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"PROVEDOR=aws\n"))

    with pytest.raises(contas_provedor.ContaError, match="PROVEDOR"):
        contas_provedor.carregar_conta("exemplo")


def test_carregar_conta_chave_do_provedor_ausente_levanta_erro(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"PROVEDOR=vultr\n"))

    with pytest.raises(contas_provedor.ContaError, match="VULTR_API_KEY"):
        contas_provedor.carregar_conta("exemplo")


def test_carregar_cloudflare_ok(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    saida = b"CF_API_TOKEN=tok123\nCF_ZONE_ID=zone456\n"
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=saida))

    dados = contas_provedor.carregar_cloudflare()
    assert dados == {"CF_API_TOKEN": "tok123", "CF_ZONE_ID": "zone456"}
    cmd, _kwargs = chamadas[0]
    assert cmd[-1].endswith("plataforma" + __import__("os").sep + ".env.cloudflare.enc")


def test_carregar_cloudflare_chave_ausente_levanta_erro(monkeypatch, tmp_path):
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    chamadas = []
    monkeypatch.setattr(contas_provedor.subprocess, "run", _run_falso(chamadas, stdout=b"CF_API_TOKEN=tok123\n"))

    with pytest.raises(contas_provedor.ContaError, match="CF_ZONE_ID"):
        contas_provedor.carregar_cloudflare()
