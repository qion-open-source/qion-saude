import getpass
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_WORKFLOWS_DIR = Path(__file__).parent.parent.parent / ".github" / "workflows"
_WORKFLOWS = ["deploy-classico.yml", "deploy-multicliente.yml"]
_REGEX_IP = r"^((25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])\.){3}(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])$"
_REGEX_VERSAO = r"^v[0-9]+\.[0-9]+\.[0-9]+$"
_CHAMADA_NGINX = "bash /opt/qion/deploy/atualizar-nginx-conf.sh"
_RESTART = "sudo -n /usr/bin/systemctl restart qion"
_CONFERENCIA_SUDO = '"sudo -n -u qion true && sudo -n -l /usr/bin/systemctl restart qion >/dev/null"'
_COMPARACAO_NGINX = "sudo -n -u qion cmp -s /opt/qion/deploy/nginx-http.conf /etc/nginx/conf.d/qion.conf"
_ENSAIO_RSYNC = 'rsync -n -az --itemize-changes --rsync-path="sudo -n -u qion rsync" "${opcoes[@]}"'
_OPCOES_APAGAR = ["--delete-after", "--filter='P /.*'", "--filter='P /venv/'", "--exclude='.env'", "--exclude='data/'"]
_CONFERENCIA_DONO = '"cd / && sudo -n -u qion find /opt/qion -mindepth 1 $protegidos -o ! -user qion -print"'
_CONDICAO_PURGA = "if: ${{ !cancelled() && steps.envio.outcome == 'success' && inputs.purge_cache }}"
_LISTA_APAGADOS = 'grep \'^\\*deleting\' "$RUNNER_TEMP/rsync-ensaio.txt" || echo "nenhum"'


def _ler(nome):
    return (_WORKFLOWS_DIR / nome).read_text(encoding="utf-8")


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_declara_permissions_contents_read_quando_arquivo_lido(nome):
    texto = _ler(nome)

    assert re.search(r"^permissions:\n  contents: read$", texto, re.MULTILINE)


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_valida_entradas_antes_de_qualquer_outro_passo_quando_arquivo_lido(nome):
    texto = _ler(nome)

    posicao_validacao = texto.find("- name: Validar entradas")
    posicoes_sensiveis = [texto.find("actions/checkout"), texto.find("Configurar chave SSH")]

    assert posicao_validacao != -1
    assert all(p == -1 or posicao_validacao < p for p in posicoes_sensiveis)


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_valida_formato_de_versao_e_ip_quando_arquivo_lido(nome):
    texto = _ler(nome)

    assert _REGEX_IP in texto
    assert _REGEX_VERSAO in texto


@pytest.mark.parametrize(
    "ip,valido",
    [
        ("203.0.113.10", True),
        ("0.0.0.0", True),
        ("255.255.255.255", True),
        ("999.1.1.1", False),
        ("256.256.256.256", False),
        ("203.0.113.010", False),
        ("1.2.3", False),
        ("10.0.0.1;id", False),
    ],
)
def test_regex_de_ip_aceita_so_octetos_de_0_a_255_sem_zero_a_esquerda(ip, valido):
    assert bool(re.match(_REGEX_IP, ip)) is valido


def test_classico_envia_codigo_como_qion_sem_chown():
    texto = _ler("deploy-classico.yml")

    assert 'rsync -az --rsync-path="sudo -n -u qion rsync" \\\n' in texto
    assert texto.count("rsync -az") == 1
    assert "--chown" not in texto
    assert '"qion-ci@$IP:/opt/qion/"' in texto


def test_classico_confere_usuario_qion_antes_do_rsync():
    texto = _ler("deploy-classico.yml")

    posicao_conferencia = texto.find('"id -u qion >/dev/null"')
    posicao_rsync = texto.find("rsync -az")

    assert posicao_conferencia != -1
    assert posicao_conferencia < posicao_rsync


def test_classico_recusa_instancia_com_git_antes_do_rsync():
    texto = _ler("deploy-classico.yml")

    posicao_guarda = texto.find('"sudo -n -u qion test -e /opt/qion/.git" || rc=$?')
    posicao_rsync = texto.find("rsync -az")

    assert posicao_guarda != -1
    assert posicao_guarda < posicao_rsync
    assert 'if [ "$rc" = "0" ]; then' in texto
    assert 'if [ "$rc" != "1" ]; then' in texto


def test_classico_envio_apaga_o_que_saiu_do_codigo_e_protege_o_que_so_existe_no_servidor():
    texto = _ler("deploy-classico.yml")

    assert all(opcao in texto for opcao in _OPCOES_APAGAR)
    assert "--delete-excluded" not in texto
    assert texto.count('"${opcoes[@]}"') == 2


def test_classico_lista_o_que_vai_apagar_antes_do_envio_de_verdade():
    texto = _ler("deploy-classico.yml")

    posicao_ensaio = texto.find(_ENSAIO_RSYNC)
    posicao_envio = texto.find("rsync -az")

    assert -1 < posicao_ensaio < posicao_envio
    assert _LISTA_APAGADOS in texto


def test_classico_para_antes_do_envio_quando_ha_arquivo_de_outro_dono():
    texto = _ler("deploy-classico.yml")

    posicao_conferencia = texto.find("-o ! -user qion -print")
    posicao_ensaio = texto.find("rsync -n -az")

    assert -1 < posicao_conferencia < posicao_ensaio
    assert "como root, rode chown -R qion:qion /opt/qion e acione o workflow de novo" in texto


def test_classico_confere_dono_a_partir_da_raiz():
    texto = _ler("deploy-classico.yml")

    assert _CONFERENCIA_DONO in texto
    assert texto.count("sudo -n -u qion find") == 1


@pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("bash") or os.geteuid() == 0,
    reason="exige bash no Linux e usuário sem root",
)
def test_classico_conferencia_de_dono_roda_a_partir_de_pasta_sem_leitura(tmp_path):
    texto = _ler("deploy-classico.yml")
    servidor = tmp_path / "opt_qion"
    (servidor / "app").mkdir(parents=True)
    (servidor / "app" / "main.py").write_text("", encoding="utf-8")
    casa = tmp_path / "casa_qion_ci"
    casa.mkdir()
    linhas = [linha.strip() for linha in texto.splitlines() if linha.strip().startswith("protegidos=")]
    remoto = re.search(r'"qion-ci@\$IP" "([^"]*find /opt/qion[^"]*)"\)', texto).group(1)
    remoto = remoto.replace("sudo -n -u qion ", "").replace("-user qion", f"-user {getpass.getuser()}")
    script = "\n".join(["chmod 000 .", *linhas, f'remoto="{remoto}"', 'bash -c "$remoto"'])

    try:
        resultado = subprocess.run(
            ["bash", "-c", script.replace("/opt/qion", str(servidor))],
            cwd=casa,
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        casa.chmod(0o755)

    assert resultado.returncode == 0, resultado.stderr
    assert resultado.stdout == ""


def test_classico_so_purga_o_cache_quando_o_codigo_foi_enviado():
    texto = _ler("deploy-classico.yml")

    assert "(apaga no servidor o que saiu do código)\n        id: envio\n" in texto
    assert _CONDICAO_PURGA in texto
    assert "if: ${{ !cancelled() && inputs.purge_cache }}" not in texto


def test_multicliente_para_com_mudanca_local_antes_do_checkout():
    texto = _ler("deploy-multicliente.yml")

    posicao_status = texto.find("sudo -n -u qion git -C /opt/qion status --porcelain --untracked-files=no")
    posicao_checkout = texto.find("sudo -n -u qion git -C /opt/qion checkout $VERSAO")

    assert posicao_status != -1
    assert posicao_status < posicao_checkout
    assert "sudo -n -u qion git -C /opt/qion status --short --untracked-files=no" in texto
    assert "cd /opt/qion\n" not in texto


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_nunca_forca_checkout(nome):
    texto = _ler(nome)

    assert "checkout -f" not in texto
    assert "checkout --force" not in texto


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_confere_nginx_depois_do_restart_sem_recarregar(nome):
    texto = _ler(nome)

    posicao_restart = texto.find(_RESTART)
    posicao_nginx = texto.find(_COMPARACAO_NGINX)

    assert -1 < posicao_restart < posicao_nginx
    assert "if ! sudo -n -u qion test -f /opt/qion/deploy/atualizar-nginx-conf.sh; then" in texto
    assert f"como root, rode {_CHAMADA_NGINX}'" in texto
    assert texto.count(_CHAMADA_NGINX) == 1
    assert "systemctl reload nginx" not in texto


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_entra_como_qion_ci_com_segredo_proprio(nome):
    texto = _ler(nome)

    assert "root@" not in texto
    assert '"qion-ci@$IP"' in texto
    assert "SSH_KEY: ${{ secrets.DEPLOY_CI_SSH_KEY }}" in texto
    assert "secrets.DEPLOY_SSH_KEY" not in texto


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_confere_sudo_antes_de_mudar_o_servidor(nome):
    texto = _ler(nome)

    posicao_conferencia = texto.find(_CONFERENCIA_SUDO)
    posicoes_mudanca = [texto.find("rsync -az"), texto.find("git -C /opt/qion fetch"), texto.find(_RESTART)]

    assert posicao_conferencia != -1
    assert all(p == -1 or posicao_conferencia < p for p in posicoes_mudanca)
    assert "rode deploy/criar-usuario-deploy.sh (docs/runbook_usuario_deploy.md)" in texto


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_so_usa_sudo_nao_interativo_e_restart_liberado(nome):
    texto = _ler(nome)

    linhas_servidor = [linha for linha in texto.splitlines() if "sudo " in linha and "apt-get" not in linha]

    assert linhas_servidor
    assert all(opcao == "-n" for linha in linhas_servidor for opcao in re.findall(r"sudo (\S+)", linha))
    assert texto.count(_RESTART) == 1
    assert texto.count("systemctl restart qion") == 2


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_job_deploy_usa_environment_producao(nome):
    texto = _ler(nome)

    assert "\njobs:\n  deploy:\n    environment: producao\n    runs-on: ubuntu-latest\n" in texto
    assert texto.count("environment:") == 1


@pytest.mark.parametrize("nome", _WORKFLOWS)
def test_workflow_imprime_estado_do_servico_logo_depois_do_restart(nome):
    texto = _ler(nome)

    assert f"{_RESTART}\n            systemctl status qion --no-pager\n" in texto


_CONFERIDOR = "deploy/conferir_segredo_de_sessao.py"
_CONFERENCIA_SEGREDO = "sudo -n -u qion /opt/qion/venv/bin/python -I - /opt/qion/.env"


def test_multicliente_confere_segredo_da_versao_nova_antes_do_checkout():
    texto = _ler("deploy-multicliente.yml")

    posicao_fetch = texto.find("sudo -n -u qion git -C /opt/qion fetch --tags")
    posicao_conferencia = texto.find(f"sudo -n -u qion git -C /opt/qion show $VERSAO:{_CONFERIDOR}")
    posicao_checkout = texto.find("sudo -n -u qion git -C /opt/qion checkout $VERSAO")

    assert -1 < posicao_fetch < posicao_conferencia < posicao_checkout
    assert f"cat-file -e $VERSAO:{_CONFERIDOR}" in texto
    assert f"| (cd / && {_CONFERENCIA_SEGREDO})" in texto


def test_classico_confere_segredo_da_tag_antes_do_envio():
    texto = _ler("deploy-classico.yml")

    posicao_conferencia = texto.find(f'"cd / && {_CONFERENCIA_SEGREDO}" \\\n            < {_CONFERIDOR}')
    posicao_ensaio = texto.find("rsync -n -az")

    assert -1 < posicao_conferencia < posicao_ensaio
