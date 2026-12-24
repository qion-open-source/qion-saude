from pathlib import Path

_TEMPLATE = Path(__file__).parent.parent.parent / "deploy" / "cloud-init-cliente.yaml.tmpl"
_ARQUIVO_SSHD = [
    "  - path: /etc/ssh/sshd_config.d/01-qion-sem-senha.conf",
    "    owner: root:root",
    '    permissions: "0644"',
    "    content: |",
    "      PasswordAuthentication no",
    "      KbdInteractiveAuthentication no",
    "      PermitRootLogin prohibit-password",
    "",
]
_RECARREGA_SSHD = "sshd -t && systemctl try-reload-or-restart ssh"


def _linhas():
    return _TEMPLATE.read_text(encoding="utf-8").splitlines()


def _runcmd():
    linhas = _linhas()
    inicio = linhas.index("runcmd:")
    return [linha[4:] for linha in linhas[inicio + 1 :] if linha.startswith("  - ")]


def _indice(itens, trecho):
    return next((i for i, item in enumerate(itens) if trecho in item), -1)


def test_cloud_init_desliga_a_senha_do_ssh_pelo_proprio_cloud_init():
    assert "ssh_pwauth: false" in _linhas()


def test_cloud_init_grava_o_arquivo_do_sshd_que_vale_antes_do_da_imagem():
    linhas = _linhas()
    inicio = _indice(linhas, _ARQUIVO_SSHD[0])

    assert inicio >= 0
    assert linhas[inicio : inicio + len(_ARQUIVO_SSHD)] == _ARQUIVO_SSHD


def test_cloud_init_confere_e_recarrega_o_sshd_depois_do_firewall_e_antes_do_nginx():
    passos = _runcmd()
    idx_firewall = _indice(passos, "configurar-firewall-cliente.sh")
    idx_sshd = _indice(passos, _RECARREGA_SSHD)
    idx_nginx = _indice(passos, "nginx -t && systemctl reload nginx")

    assert -1 < idx_firewall < idx_sshd < idx_nginx
    assert 'echo "QION: sshd falhou"; exit 1' in passos[idx_sshd]
