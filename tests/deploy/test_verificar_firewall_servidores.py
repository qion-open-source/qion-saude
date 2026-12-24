import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_MODULO = Path(__file__).parent.parent.parent / "deploy" / "verificar_firewall_servidores.py"

_ESPERADAS = {"198.51.100.0/24", "2001:db8::/32"}
_STATUS_OK = (
    "Status: active\nLogging: on (low)\n"
    "Default: deny (incoming), allow (outgoing), disabled (routed)\nNew profiles: skip\n"
)
_REGRAS_OK = (
    "Added user rules (see 'ufw status' for running firewall):\n"
    "ufw allow 22/tcp\n"
    "ufw allow from 198.51.100.0/24 to any port 443 proto tcp comment 'cloudflare'\n"
    "ufw allow from 2001:db8::/32 to any port 443 proto tcp comment 'cloudflare'\n"
)
_IP = "203.0.113.20"


def _carregar():
    spec = importlib.util.spec_from_file_location("verificar_firewall_servidores", _MODULO)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _entrada(hostname, instancia, nome, serial="0A1B", provedor="vultr", conta="exemplo"):
    return {
        "hostname": hostname,
        "cert_id": "1",
        "serial": serial,
        "expira_em": "2041-01-01T00:00:00Z",
        "provedor": provedor,
        "conta": conta,
        "instancia": instancia,
        "nome_instancia": nome,
    }


def _servidor(nome="exemplo-qion", certificados=(("exemplo.origins.qion.site", "0A1B"),)):
    return {
        "provedor": "vultr",
        "conta": "exemplo",
        "instancia": "i-1",
        "nome": nome,
        "certificados": list(certificados),
    }


class _SshFalso:
    def __init__(self, status=_STATUS_OK, regras=_REGRAS_OK, codigo=0, serial="0A1B", falha=None):
        self.comandos = []
        self._saidas = {"status": status, "show": regras}
        self._codigo = codigo
        self._serial = serial
        self._falha = falha

    def __call__(self, chave, ip, tentativas=1):
        self.ip = ip
        self.tentativas = tentativas
        return self

    def rodar(self, comando, entrada=None):
        self.comandos.append(comando)
        saida = self._saidas["status" if "status" in comando else "show"]
        erro = f"ssh: connect to host {_IP} port 22" if self._codigo else ""
        return subprocess.CompletedProcess([], self._codigo, saida, erro)

    def certificado_servido(self, hostname):
        if self._falha:
            return {"falha": self._falha}
        return {"serial": self._serial} if self._serial else {}


def test_faixas_esperadas_le_as_22_faixas_do_nginx_http_conf():
    m = _carregar()
    faixas = m.faixas_esperadas(m._NGINX_HTTP)
    assert len(faixas) == 22
    assert {"173.245.48.0/20", "2c0f:f248::/32"} <= faixas


def test_firewall_conforme_sem_achados():
    m = _carregar()
    assert m.analisar_firewall(_STATUS_OK, _REGRAS_OK, _ESPERADAS) == []


def test_ufw_inativo_e_critico():
    m = _carregar()
    assert ("CRITICO", "ufw inativo") in m.analisar_firewall("Status: inactive\n", _REGRAS_OK, _ESPERADAS)


def test_entrada_liberada_por_padrao_e_critica():
    m = _carregar()
    status = _STATUS_OK.replace("deny (incoming)", "allow (incoming)")
    assert m.analisar_firewall(status, _REGRAS_OK, _ESPERADAS) == [("CRITICO", "entrada não negada por padrão")]


def test_faixa_sem_regra_e_critica():
    m = _carregar()
    regras = _REGRAS_OK.replace("ufw allow from 2001:db8::/32 to any port 443 proto tcp comment 'cloudflare'\n", "")
    assert m.analisar_firewall(_STATUS_OK, regras, _ESPERADAS) == [
        ("CRITICO", "faixa da Cloudflare sem regra na 443: 2001:db8::/32")
    ]


def test_faixa_fora_do_arquivo_liberada_e_alerta():
    m = _carregar()
    regras = _REGRAS_OK + "ufw allow from 192.0.2.0/24 to any port 443 proto tcp comment 'cloudflare'\n"
    assert m.analisar_firewall(_STATUS_OK, regras, _ESPERADAS) == [
        ("ALERTA", "faixa fora de nginx-http.conf liberada na 443: 192.0.2.0/24")
    ]


def test_outra_regra_na_80_ou_443_e_alerta_sem_expor_origem():
    m = _carregar()
    regras = _REGRAS_OK + "ufw allow 80/tcp\nufw allow from 192.0.2.7 to any port 443 proto tcp\n"
    achados = m.analisar_firewall(_STATUS_OK, regras, _ESPERADAS)
    assert [nivel for nivel, _ in achados] == ["ALERTA", "ALERTA"]
    assert all("192.0.2.7" not in detalhe for _, detalhe in achados)
    assert all("22/tcp" not in detalhe for _, detalhe in achados)


def test_servidores_do_inventario_agrupa_por_instancia():
    m = _carregar()
    dados = {
        "origin_ca": [
            _entrada("a.origins.qion.site", "i-1", "exemplo-qion"),
            _entrada("b.origins.qion.site", "i-1", "exemplo-qion", serial="0C"),
            _entrada("c.origins.qion.site", "i-2", "outro-qion"),
        ]
    }
    servidores = m.servidores_do_inventario(dados)
    assert [s["nome"] for s in servidores] == ["exemplo-qion", "outro-qion"]
    assert servidores[0]["certificados"] == [("a.origins.qion.site", "0A1B"), ("b.origins.qion.site", "0C")]


def test_resolver_ip_vultr_pela_instancia(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m.contas_provedor, "carregar_conta", lambda c: {"PROVEDOR": "vultr", "VULTR_API_KEY": "k"})
    instancias = [{"id": "i-0", "main_ip": "203.0.113.1"}, {"id": "i-1", "main_ip": _IP}]
    monkeypatch.setattr(m.vultr_api, "listar_instancias", lambda chave: instancias)
    assert m.resolver_ip(_servidor()) == _IP


def test_resolver_ip_vultr_instancia_ausente_falha(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m.contas_provedor, "carregar_conta", lambda c: {"PROVEDOR": "vultr", "VULTR_API_KEY": "k"})
    monkeypatch.setattr(m.vultr_api, "listar_instancias", lambda chave: [])
    with pytest.raises(m.ResolucaoError):
        m.resolver_ip(_servidor())


def test_resolver_ip_provedor_divergente_falha(monkeypatch):
    m = _carregar()
    conta = {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "t"}
    monkeypatch.setattr(m.contas_provedor, "carregar_conta", lambda c: conta)
    with pytest.raises(m.ResolucaoError):
        m.resolver_ip(_servidor())


def test_resolver_ip_digitalocean_por_doctl_sem_token_no_argv(monkeypatch):
    m = _carregar()
    conta = {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "token-do-teste"}
    monkeypatch.setattr(m.contas_provedor, "carregar_conta", lambda c: conta)
    chamadas = []

    def _run(cmd, **kwargs):
        chamadas.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{_IP}\n", stderr="")

    monkeypatch.setattr(m.subprocess, "run", _run)
    servidor = dict(_servidor(), provedor="digitalocean", instancia="100000001")
    assert m.resolver_ip(servidor) == _IP
    cmd, kwargs = chamadas[0]
    assert cmd[:5] == ["doctl", "compute", "droplet", "get", "100000001"]
    assert "token-do-teste" not in " ".join(cmd)
    assert kwargs["env"]["DIGITALOCEAN_ACCESS_TOKEN"] == "token-do-teste"
    assert kwargs["encoding"] == "utf-8"


def test_verificar_servidor_so_le_por_ssh(monkeypatch):
    m = _carregar()
    ssh = _SshFalso()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", ssh)
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert [(r.nivel, r.tipo) for r in resultados] == [("OK", "firewall"), ("OK", "certificado")]
    assert ssh.comandos == ["LC_ALL=C ufw status verbose", "LC_ALL=C ufw show added"]


def test_serial_divergente_e_critico(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso(serial="0FFF"))
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert resultados[-1].nivel == "CRITICO"
    assert "difere do inventário" in resultados[-1].detalhe


def test_certificado_servido_ilegivel_e_critico(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso(serial=None))
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert (resultados[-1].nivel, resultados[-1].tipo) == ("CRITICO", "certificado")


# Item 19.81: sem resposta na leitura do certificado tem mensagem própria, distinta de ilegível.
def test_certificado_servido_nao_lido_tem_mensagem_propria(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso(falha="o servidor não respondeu na 443 em 15 s"))
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert (resultados[-1].nivel, resultados[-1].detalhe) == (
        "CRITICO",
        "exemplo.origins.qion.site: certificado servido não lido (o servidor não respondeu na 443 em 15 s)",
    )


def test_ssh_que_falha_e_critico_sem_ip(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso(codigo=255))
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert [(r.nivel, r.tipo) for r in resultados] == [("CRITICO", "ssh")]
    assert _IP not in resultados[0].detalhe


def test_main_segue_para_o_proximo_servidor_e_nao_imprime_ip(monkeypatch, tmp_path, capsys):
    m = _carregar()
    inventario = tmp_path / "certificados.json"
    entradas = [
        _entrada("a.origins.qion.site", "i-1", "exemplo-qion"),
        _entrada("b.origins.qion.site", "i-2", "outro-qion"),
    ]
    dados = {"versao": 1, "origin_ca": entradas, "custom_hostnames": []}
    inventario.write_text(json.dumps(dados), encoding="utf-8")
    chamadas = []
    monkeypatch.setattr(m.provisionamento_comum, "preparar_console", lambda: chamadas.append(1))

    def _resolver(servidor):
        if servidor["instancia"] == "i-1":
            raise m.ResolucaoError("instância i-1 não encontrada na conta exemplo")
        return _IP

    monkeypatch.setattr(m, "resolver_ip", _resolver)
    monkeypatch.setattr(m, "faixas_esperadas", lambda caminho: _ESPERADAS)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso())
    assert m.main(["--inventario", str(inventario)]) == 2
    saida = capsys.readouterr().out
    assert chamadas == [1]
    assert "CRITICO  ip" in saida and "exemplo-qion" in saida
    assert "OK       firewall         outro-qion" in saida
    assert _IP not in saida


def test_main_inventario_ausente_e_critico(tmp_path, capsys):
    m = _carregar()
    assert m.main(["--inventario", str(tmp_path / "ausente.json")]) == 2
    assert "CRITICO  inventario" in capsys.readouterr().out


def test_main_erro_inesperado_sai_critico_sem_mensagem(monkeypatch, tmp_path, capsys):
    m = _carregar()
    inventario = tmp_path / "certificados.json"
    dados = {"versao": 1, "origin_ca": [_entrada("a.origins.qion.site", "i-1", "exemplo-qion")], "custom_hostnames": []}
    inventario.write_text(json.dumps(dados), encoding="utf-8")

    def _explodir(*args):
        raise RuntimeError(f"falha em {_IP}")

    monkeypatch.setattr(m, "verificar_servidor", _explodir)
    assert m.main(["--inventario", str(inventario)]) == 2
    saida = capsys.readouterr().out
    assert "erro inesperado: RuntimeError" in saida
    assert _IP not in saida


def test_ssh_que_falha_mostra_o_motivo_sem_ip(monkeypatch):
    m = _carregar()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", _SshFalso(codigo=255))
    resultados = m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert resultados[0].detalhe == "leitura do ufw falhou (código 255): ssh: connect to host <ip> port 22"


def test_leitura_do_ufw_tenta_de_novo_quando_o_ssh_falha(monkeypatch):
    m = _carregar()
    falso = _SshFalso()
    monkeypatch.setattr(m, "resolver_ip", lambda s: _IP)
    monkeypatch.setattr(m.instalar_origin_ca, "_Servidor", falso)
    m.verificar_servidor(_servidor(), "chave", _ESPERADAS)
    assert falso.tentativas == 2
