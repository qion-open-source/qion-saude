import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "preparar-base-cliente.sh"


def _linhas():
    return _SCRIPT.read_text(encoding="utf-8").splitlines()


def test_needrestart_so_lista_servicos():
    assert "export NEEDRESTART_MODE=l" in _linhas()


def test_needrestart_nunca_em_modo_automatico():
    assert not any("NEEDRESTART_MODE=a" in linha for linha in _linhas())


def test_needrestart_definido_antes_do_primeiro_apt_get():
    linhas = _linhas()
    idx_modo = linhas.index("export NEEDRESTART_MODE=l")
    idx_apt = next(i for i, linha in enumerate(linhas) if "apt-get " in linha)
    assert idx_modo < idx_apt


_LOCK_TIMEOUT = r"""printf 'DPkg::Lock::Timeout "600";\n' > /etc/apt/apt.conf.d/90qion-lock-timeout"""


def test_timeout_do_lock_do_dpkg_antes_do_primeiro_apt():
    linhas = _linhas()
    idx_lock = linhas.index(_LOCK_TIMEOUT)
    idx_apt = next(i for i, linha in enumerate(linhas) if linha.startswith(("apt", "add-apt-repository")))
    assert idx_lock < idx_apt


def test_apt_get_update_sempre_com_nova_tentativa():
    linhas = _linhas()
    assert "apt-get update" not in linhas
    assert linhas.count("apt_update") == 2
    assert "        apt-get update && return 0" in linhas


def test_add_apt_repository_sem_update_proprio():
    assert "com_nova_tentativa add-apt-repository -y -n ppa:deadsnakes/ppa" in _linhas()


def test_base_nao_cria_pasta_morta_var_qion_files():
    texto = _SCRIPT.read_text(encoding="utf-8")
    assert "/var/qion/files" not in texto
    assert "FILES_DIR" not in texto


def test_base_do_cliente_instala_rsync_para_o_backup_incremental():
    assert "    nginx sqlite3 git rsync \\" in _linhas()


def test_comandos_que_baixam_da_rede_tem_nova_tentativa():
    linhas = _linhas()
    for comando in (
        "com_nova_tentativa apt-get -y upgrade",
        "com_nova_tentativa apt-get install -y software-properties-common",
        "com_nova_tentativa add-apt-repository -y -n ppa:deadsnakes/ppa",
        "com_nova_tentativa apt-get install -y \\",
    ):
        assert comando in linhas, comando
    assert not [linha for linha in linhas if linha.startswith(("apt-get", "add-apt-repository"))]


def test_nova_tentativa_definida_antes_do_primeiro_uso():
    linhas = _linhas()
    assert "com_nova_tentativa() {" in linhas
    definicao = linhas.index("com_nova_tentativa() {")
    primeiro_uso = next(i for i, linha in enumerate(linhas) if linha.startswith("com_nova_tentativa "))
    assert definicao < primeiro_uso
    assert '        "$@" && return 0' in linhas[definicao:primeiro_uso]


def _funcao_nova_tentativa():
    linhas = _linhas()
    assert "com_nova_tentativa() {" in linhas
    inicio = linhas.index("com_nova_tentativa() {")
    fim = linhas.index("}", inicio)
    return "\n".join(linhas[inicio : fim + 1])


def _rodar_com_falhas(tmp_path, falhas):
    contador = tmp_path / "chamadas"
    programa = (
        "sleep() { :; }\n"
        + _funcao_nova_tentativa()
        + "\nbaixar() {\n"
        + f'    echo x >> "{contador}"\n'
        + f'    [ "$(wc -l < "{contador}")" -gt {falhas} ]\n'
        + "}\ncom_nova_tentativa baixar\n"
    )
    resultado = subprocess.run(["bash", "-c", programa], capture_output=True, text=True)
    return resultado.returncode, len(contador.read_text().splitlines())


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux")
def test_nova_tentativa_segue_quando_o_comando_volta_a_funcionar(tmp_path):
    assert _rodar_com_falhas(tmp_path, 2) == (0, 3)


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux")
def test_nova_tentativa_desiste_depois_de_10_falhas(tmp_path):
    assert _rodar_com_falhas(tmp_path, 99) == (1, 10)


_SWAP = [
    "    fallocate -l 2G /swapfile",
    "    chmod 600 /swapfile",
    "    mkswap /swapfile",
    "    swapon /swapfile",
    "    echo '/swapfile none swap sw 0 0' >> /etc/fstab",
    "    echo 'vm.swappiness=10' > /etc/sysctl.d/60-qion-swappiness.conf",
    "    sysctl -p /etc/sysctl.d/60-qion-swappiness.conf",
]


# Item 24.117 do Backlog QiON: swap de 2 GB no /etc/fstab e vm.swappiness=10 no /etc/sysctl.d também na base.
def test_base_cria_swap_permanente_com_swappiness_baixo():
    linhas = _linhas()
    assert _SWAP[0] in linhas
    inicio = linhas.index(_SWAP[0])
    assert linhas[inicio : inicio + len(_SWAP)] == _SWAP
    assert linhas.index("if [ -f /swapfile ]; then") < inicio


# Item 24.118 do Backlog QiON: marcador /etc/qion-base-pronta conferido no início e gravado só no fim.
def test_base_confere_o_marcador_no_inicio_e_grava_so_no_fim():
    linhas = _linhas()
    marcador = 'MARCADOR="/etc/qion-base-pronta"'
    assert marcador in linhas
    assert linhas.index(marcador) < linhas.index('if [ -f "$MARCADOR" ]; then')
    assert linhas[-2:] == ['touch "$MARCADOR"', 'echo "==> Base pronta."']
