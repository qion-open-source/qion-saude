# Item 19.190: com o segredo de sessão recusado, o deploy para antes do checkout (vultr e multicliente) ou do envio
# (clássico). Os testes de texto valem em qualquer sistema; os outros rodam o comando contra um servidor falso.
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_RAIZ = Path(__file__).parent.parent.parent
_WORKFLOWS = _RAIZ / ".github" / "workflows"
_CONFERIDOR = "deploy/conferir_segredo_de_sessao.py"
_VERSAO = "v1.25.0"
_SO_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux"
)
_TIPOS = pytest.mark.parametrize("tipo", ["vultr", "multicliente"])

_spec = importlib.util.spec_from_file_location(
    "atualizar_clientes_vultr", _RAIZ / "deploy" / "atualizar_clientes_vultr.py"
)
atualizar_clientes_vultr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(atualizar_clientes_vultr)

_FETCH_AO_CHECKOUT_VULTR = (
    "sudo -u qion git fetch --tags && "
    f"if sudo -u qion git cat-file -e {_VERSAO}:{_CONFERIDOR} 2>/dev/null; then "
    f"sudo -u qion git show {_VERSAO}:{_CONFERIDOR} | sudo -u qion venv/bin/python -I - /opt/qion/.env; "
    f"else echo 'Versao sem {_CONFERIDOR}: segredo de sessao nao conferido'; fi && "
    f"sudo -u qion git checkout {_VERSAO} && "
)
_FETCH_AO_CHECKOUT_MULTICLIENTE = f"""
            sudo -n -u qion git -C /opt/qion fetch --tags
            if sudo -n -u qion git -C /opt/qion cat-file -e $VERSAO:{_CONFERIDOR} 2>/dev/null; then
              sudo -n -u qion git -C /opt/qion show $VERSAO:{_CONFERIDOR} \\
                | (cd / && sudo -n -u qion /opt/qion/venv/bin/python -I - /opt/qion/.env)
            else
              echo 'Versao sem {_CONFERIDOR}: segredo de sessao nao conferido'
            fi
            sudo -n -u qion git -C /opt/qion checkout $VERSAO
"""
_SUDO_FALSO = """#!/bin/bash
echo "$*" >> "$REGISTRO"
case "$*" in
  *" fetch --tags"*) exit "$FETCH" ;;
  *" cat-file -e "*) exit "$SEM_CONFERIDOR" ;;
  *" -I - "*) cat > /dev/null; exit "$RECUSADO" ;;
esac
"""


def _comando_vultr(monkeypatch):
    comandos = []
    monkeypatch.setattr(atualizar_clientes_vultr, "_rodar_ssh", lambda _ip, comando, _chave: comandos.append(comando))
    atualizar_clientes_vultr._atualizar_release("203.0.113.10", _VERSAO, "~/.ssh/qion_deploy")
    return comandos[0]


def _remoto_multicliente():
    texto = (_WORKFLOWS / "deploy-multicliente.yml").read_text(encoding="utf-8")
    passo = texto.split("- name: git fetch/checkout", 1)[1]
    return passo.split('"qion-ci@$IP" "', 1)[1].split('\n          "\n', 1)[0] + "\n"


def _comando(tipo, monkeypatch):
    if tipo == "vultr":
        return _comando_vultr(monkeypatch)
    # O que o bash do GitHub manda ao servidor depois de ler o texto entre aspas duplas.
    remoto = _remoto_multicliente().replace("\\\n", "").replace('\\"', '"').replace("\\$", "\0")
    return remoto.replace("$VERSAO", _VERSAO).replace("$REQ_CHANGED", "false").replace("\0", "$")


def _rodar(comando, tmp_path, fetch=0, sem_conferidor=0, recusado=0):
    servidor, programas, registro = tmp_path / "opt_qion", tmp_path / "bin", tmp_path / "registro.txt"
    servidor.mkdir()
    programas.mkdir()
    registro.write_text("", encoding="utf-8")
    falsos = {
        "sudo": _SUDO_FALSO,
        "systemctl": '#!/bin/bash\necho "systemctl $*" >> "$REGISTRO"\n',
        "curl": "#!/bin/bash\nprintf 200\n",
        "sleep": "#!/bin/bash\n",
    }
    for nome, conteudo in falsos.items():
        (programas / nome).write_text(conteudo, encoding="utf-8")
        (programas / nome).chmod(0o755)
    resultado = subprocess.run(
        ["bash", "-c", comando.replace("/opt/qion", str(servidor))],
        capture_output=True,
        text=True,
        timeout=20,
        env={
            "PATH": f"{programas}{os.pathsep}{os.environ['PATH']}",
            "REGISTRO": str(registro),
            "FETCH": str(fetch),
            "SEM_CONFERIDOR": str(sem_conferidor),
            "RECUSADO": str(recusado),
        },
    )
    return resultado.returncode, registro.read_text(encoding="utf-8")


def test_vultr_liga_fetch_conferencia_e_checkout_sem_deixar_passar_falha(monkeypatch):
    assert _FETCH_AO_CHECKOUT_VULTR in _comando_vultr(monkeypatch)


def test_multicliente_para_na_primeira_falha_do_fetch_ao_checkout():
    remoto = _remoto_multicliente()

    assert remoto.startswith("\n            set -e\n")
    assert "set +e" not in remoto
    assert _FETCH_AO_CHECKOUT_MULTICLIENTE in remoto


def test_classico_termina_o_passo_na_conferencia_e_so_depois_envia():
    texto = (_WORKFLOWS / "deploy-classico.yml").read_text(encoding="utf-8")

    assert f"            < {_CONFERIDOR}\n\n      - name: Enviar código via rsync" in texto


@pytest.mark.parametrize("nome", ["deploy-classico.yml", "deploy-multicliente.yml"])
def test_workflow_nao_segue_depois_de_passo_que_falhou(nome):
    linhas = [linha.strip() for linha in (_WORKFLOWS / nome).read_text(encoding="utf-8").splitlines()]
    condicoes = [linha for linha in linhas if linha.startswith("if: ")]

    assert not [linha for linha in linhas if linha.startswith(("continue-on-error", "shell:"))]
    # Só a purga do cache roda depois de falha, e só se o envio terminou bem.
    assert [c for c in condicoes if "cancelled()" in c or "always()" in c or "failure()" in c] == (
        ["if: ${{ !cancelled() && steps.envio.outcome == 'success' && inputs.purge_cache }}"]
        if nome == "deploy-classico.yml"
        else []
    )


@_SO_LINUX
@_TIPOS
def test_segredo_recusado_para_antes_do_checkout(tipo, monkeypatch, tmp_path):
    codigo, registro = _rodar(_comando(tipo, monkeypatch), tmp_path, recusado=1)

    assert codigo != 0
    assert " -I - " in registro
    assert " checkout " not in registro
    assert "restart" not in registro


@_SO_LINUX
@_TIPOS
def test_fetch_que_falha_para_antes_da_conferencia(tipo, monkeypatch, tmp_path):
    codigo, registro = _rodar(_comando(tipo, monkeypatch), tmp_path, fetch=1)

    assert codigo != 0
    assert " fetch --tags" in registro
    assert " -I - " not in registro
    assert " checkout " not in registro


@_SO_LINUX
@_TIPOS
@pytest.mark.parametrize("sem_conferidor", [0, 1], ids=["com_conferidor", "versao_sem_conferidor"])
def test_segredo_aceito_ou_versao_sem_conferidor_segue_ate_o_restart(tipo, sem_conferidor, monkeypatch, tmp_path):
    codigo, registro = _rodar(_comando(tipo, monkeypatch), tmp_path, sem_conferidor=sem_conferidor)

    assert codigo == 0
    assert (" -I - " in registro) is (sem_conferidor == 0)
    assert -1 < registro.find(" checkout ") < registro.find("systemctl restart qion")


# Prova que o servidor falso enxerga a falha: sem o && ou sem o set -e, o checkout roda com o segredo recusado.
@_SO_LINUX
@_TIPOS
def test_sem_o_encadeamento_o_checkout_rodaria(tipo, monkeypatch, tmp_path):
    comando = _comando(tipo, monkeypatch)
    antes, depois = {
        "vultr": ("fi && sudo -u qion git checkout", "fi; sudo -u qion git checkout"),
        "multicliente": ("set -e\n", "\n"),
    }[tipo]
    assert comando.count(antes) == 1

    _, registro = _rodar(comando.replace(antes, depois), tmp_path, recusado=1)

    assert " checkout " in registro
