import importlib.util
import json
import re
import subprocess
import types
from pathlib import Path

import httpx
import pytest
from cryptography import x509

_RAIZ = Path(__file__).parent.parent.parent
_MODULO_PATH = _RAIZ / "deploy" / "instalar_origin_ca.py"
_HOST = "app.qion.site"
_IP = "203.0.113.10"
_CERT_ID_NOVO = "cert-novo"
_CERT_ID_ANTIGO = "cert-antigo"
_ORIGIN = "/etc/ssl/qion-origin/origin.pem"
_CHAVE = "/etc/ssl/qion-origin/origin-key.pem"
_SITE = "/etc/nginx/sites-available/qion"
_ESCRITA = ("cat >", "mv ", "cp ", "rm ", "ln ", "chmod", "systemctl reload")
_RESTAURA = "[ -e "


def _carregar():
    spec = importlib.util.spec_from_file_location("instalar_origin_ca", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class _Resposta:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _serial(pem):
    return x509.load_pem_x509_certificate(pem.encode()).serial_number


class _Ambiente:
    def __init__(self, monkeypatch):
        self.mod = _carregar()
        self.eventos = []
        self.posts = []
        self.deletes = []
        self.uploads = {}
        self.uploads_brutos = {}
        self.chamadas_run = []
        self.args_ssh = []
        self.ssh_falha = False
        self.nginx_antes_ok = True
        self.nginx_depois_ok = True
        self.serial_errado = False
        self.leituras_com_serial_errado = 0
        self._erros_pendentes = 0
        self.excecoes = []
        self.dormidas = []
        self.sites_enabled = "qion\n"
        self.site_atual = "server_name antigo;\n"
        self.antigo = {"hostnames": [_HOST], "revoked_at": None}
        self.revogar_antigo_ok = True
        self.excecao_delete_antigo = None
        self.servido = 1
        self.codigo_s_client = 0
        self.cert_pem, _ = self.mod.origin_ca_cloudflare.gerar_autoassinado(_HOST)
        cf = {"CF_API_TOKEN": "cf-token-secreto", "CF_ZONE_ID": "zona"}
        monkeypatch.setattr(self.mod.contas_provedor, "carregar_cloudflare", lambda: cf)
        monkeypatch.setattr(self.mod.subprocess, "run", self._run)
        monkeypatch.setattr(self.mod.time, "sleep", self.dormidas.append)
        monkeypatch.setattr(httpx, "get", self._get)
        monkeypatch.setattr(httpx, "post", self._post)
        monkeypatch.setattr(httpx, "delete", self._delete)

    def _get(self, url, headers=None, params=None, **kwargs):
        if url.endswith(f"/certificates/{_CERT_ID_ANTIGO}"):
            return _Resposta(200, {"success": True, "result": self.antigo})
        if url.endswith("/user/tokens/verify"):
            return _Resposta(200, {"success": True, "result": {"status": "active"}})
        return _Resposta(200, {"success": True, "result": []})

    def _post(self, url, headers=None, json=None, **kwargs):
        self.posts.append(json)
        self.eventos.append("post")
        return _Resposta(200, {"success": True, "result": {"id": _CERT_ID_NOVO, "certificate": self.cert_pem}})

    def _delete(self, url, headers=None, **kwargs):
        cert_id = url.rsplit("/", 1)[1]
        self.deletes.append(cert_id)
        self.eventos.append(f"delete:{cert_id}")
        if cert_id == _CERT_ID_ANTIGO and self.excecao_delete_antigo:
            raise self.excecao_delete_antigo
        ok = self.revogar_antigo_ok or cert_id != _CERT_ID_ANTIGO
        return _Resposta(200 if ok else 500, {"success": ok})

    def _run(self, args, input=None, capture_output=False, text=False, **kwargs):
        modo_texto = text or "encoding" in kwargs
        self.chamadas_run.append({"text": text, **kwargs})
        comando = args[-1]
        self.eventos.append(f"ssh:{comando}")
        self.args_ssh.append(args)
        for trecho, excecao in self.excecoes:
            if trecho in comando:
                raise excecao
        if self.ssh_falha:
            return types.SimpleNamespace(
                returncode=255, stdout="" if modo_texto else b"", stderr="falha" if modo_texto else b"falha"
            )
        saida, codigo = "", 0
        if comando == "nginx -t":
            depois = any(".novo" in e for e in self.eventos)
            codigo = 0 if (self.nginx_depois_ok if depois else self.nginx_antes_ok) else 1
        elif "openssl s_client" in comando:
            servido = self.servido
            if self._erros_pendentes > 0:
                self._erros_pendentes -= 1
                servido += 1
            saida = f"issuer=CN=x\nserial={servido:X}\nnotAfter=Oct  5 12:00:00 2041 GMT\n"
            if self.codigo_s_client:
                saida, codigo = "", self.codigo_s_client
        elif comando.startswith("ls /etc/nginx/sites-enabled"):
            saida = self.sites_enabled
        elif comando.startswith(f"cat {_SITE}"):
            saida = self.site_atual
        elif "cat >" in comando:
            destino = comando.split("cat > ")[1].split()[0]
            self.uploads_brutos[destino] = input
            self.uploads[destino] = input if modo_texto else input.decode("utf-8")
        elif comando.endswith("systemctl reload nginx") and _RESTAURA not in comando:
            self._recarregar()
        if modo_texto:
            return types.SimpleNamespace(returncode=codigo, stdout=saida, stderr="")
        return types.SimpleNamespace(returncode=codigo, stdout=saida.encode("utf-8"), stderr=b"")

    def _recarregar(self):
        novo = self.uploads.get(_ORIGIN + ".novo")
        if novo:
            self._erros_pendentes = self.leituras_com_serial_errado
            self.servido = _serial(novo) + (1 if self.serial_errado else 0)

    def comandos(self):
        return [e[4:] for e in self.eventos if e.startswith("ssh:")]

    def rodar(self, *extra, executar=False):
        argv = ["--hostname", _HOST, "--ip", _IP, *extra]
        return self.mod.main(argv + (["--executar"] if executar else []))


@pytest.fixture
def amb(monkeypatch, tmp_path):
    (tmp_path / "qion-operacao").mkdir()
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path / "qion-operacao"))
    ambiente = _Ambiente(monkeypatch)
    ambiente.inventario = tmp_path / "qion-operacao" / "inventario" / "certificados.json"
    return ambiente


def test_renderizar_nginx_troca_dominio_e_usa_origin_ca():
    mod = _carregar()
    site = mod.renderizar_nginx(_HOST)
    assert "qion.seudominio.com.br" not in site
    assert site.count(_HOST) >= 3
    assert "letsencrypt" not in site
    assert f"ssl_certificate     {_ORIGIN};" in site
    assert f"ssl_certificate_key {_CHAVE};" in site


@pytest.mark.parametrize("host", ["app.exemplo.com", "App.qion.site", "a_b.qion.site", "qion.site", "x y.qion.site"])
def test_hostname_invalido_recusado_sem_ssh_nem_http(amb, host):
    assert amb.mod.main(["--hostname", host, "--ip", _IP]) == 1
    assert amb.eventos == []


def test_ip_invalido_recusado(amb):
    assert amb.mod.main(["--hostname", _HOST, "--ip", "nao-e-ip"]) == 1
    assert amb.eventos == []


def test_planejamento_so_le_e_imprime_diff(amb, capsys):
    assert amb.rodar("--aplicar-nginx", "--revogar-anterior", _CERT_ID_ANTIGO) == 0
    assert amb.posts == [] and amb.deletes == []
    for comando in amb.comandos():
        assert not any(trecho in comando for trecho in _ESCRITA), comando
    saida = capsys.readouterr().out
    assert "--- " in saida and "+++ " in saida and "-server_name antigo;" in saida
    assert "cf-token-secreto" not in saida


def test_planejamento_sem_aplicar_nginx_nao_lista_sites(amb):
    assert amb.rodar() == 0
    assert not any(c.startswith("ls /etc/nginx/sites-enabled") for c in amb.comandos())


def test_planejamento_falha_se_ssh_falha(amb):
    amb.ssh_falha = True
    assert amb.rodar() == 1


def test_planejamento_falha_se_nginx_atual_invalido(amb):
    amb.nginx_antes_ok = False
    assert amb.rodar() == 1
    assert amb.posts == []


def test_planejamento_falha_se_sites_enabled_tem_outra_entrada(amb):
    amb.sites_enabled = "qion\noutro\n"
    assert amb.rodar("--aplicar-nginx") == 1


def test_planejamento_aceita_sites_enabled_vazio(amb):
    amb.sites_enabled = ""
    assert amb.rodar("--aplicar-nginx") == 0


@pytest.mark.parametrize(
    "antigo",
    [{"hostnames": ["outro.qion.site"], "revoked_at": None}, {"hostnames": [_HOST], "revoked_at": "2026-01-01"}],
)
def test_planejamento_falha_com_certificado_antigo_invalido(amb, antigo):
    amb.antigo = antigo
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO) == 1


def test_execucao_feliz_com_chave_so_no_input(amb, capsys, caplog):
    assert amb.rodar("--aplicar-nginx", executar=True) == 0
    assert amb.posts[0]["hostnames"] == [_HOST]
    chave = amb.uploads[_CHAVE + ".novo"]
    assert "BEGIN PRIVATE KEY" in chave
    assert amb.uploads[_ORIGIN + ".novo"] == amb.cert_pem
    assert "server_name" in amb.uploads[_SITE + ".novo"]
    tudo = " ".join(amb.eventos) + caplog.text + capsys.readouterr().out
    assert chave.strip() not in tudo and "cf-token-secreto" not in tudo
    assert not any(chave in str(arg) for args in amb.args_ssh for arg in args)
    comandos = amb.comandos()
    troca = next(i for i, c in enumerate(comandos) if c.startswith("mv "))
    idx_t = next(i for i, c in enumerate(comandos) if c == "nginx -t" and i > troca)
    idx_reload = next(i for i, c in enumerate(comandos) if c == "systemctl reload nginx")
    assert idx_t < idx_reload
    assert re.search(r"/root/backup-origin-ca-\d{14}", " ".join(comandos))
    assert amb.deletes == []


def test_execucao_feliz_imprime_resumo(amb, capsys):
    assert amb.rodar(executar=True) == 0
    saida = capsys.readouterr().out
    cert = x509.load_pem_x509_certificate(amb.cert_pem.encode())
    assert _CERT_ID_NOVO in saida and format(cert.serial_number, "X") in saida
    assert str(cert.not_valid_after_utc.date()) in saida
    assert "Anote hostname" not in saida


def test_nginx_invalido_depois_da_troca_restaura_e_revoga_o_novo(amb):
    amb.nginx_depois_ok = False
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    comandos = amb.comandos()
    idx_restaura = next(i for i, c in enumerate(comandos) if _RESTAURA in c)
    assert not any("systemctl reload nginx" in c for c in comandos[:idx_restaura])
    assert amb.deletes == [_CERT_ID_NOVO]


def test_serial_servido_diferente_restaura_e_revoga_o_novo(amb):
    amb.serial_errado = True
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert any(_RESTAURA in c for c in amb.comandos())
    assert amb.deletes == [_CERT_ID_NOVO]


def test_revoga_antigo_so_depois_de_conferir_o_serial(amb):
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 0
    assert amb.deletes == [_CERT_ID_ANTIGO]
    idx_delete = amb.eventos.index(f"delete:{_CERT_ID_ANTIGO}")
    idx_serial = max(i for i, e in enumerate(amb.eventos) if "openssl s_client" in e)
    assert idx_serial < idx_delete


def test_falha_ao_revogar_antigo_avisa_orfao_e_mantem_novo(amb, caplog):
    amb.revogar_antigo_ok = False
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert "RECURSO ÓRFÃO" in caplog.text
    assert _CERT_ID_NOVO not in amb.deletes
    assert not any(_RESTAURA in c for c in amb.comandos())


def test_envio_por_ssh_em_bytes_utf8_sem_cr(amb):
    assert amb.rodar("--aplicar-nginx", executar=True) == 0
    for destino in (_ORIGIN + ".novo", _CHAVE + ".novo", _SITE + ".novo"):
        bruto = amb.uploads_brutos[destino]
        assert isinstance(bruto, bytes)
        assert b"\r" not in bruto
    site = amb.uploads_brutos[_SITE + ".novo"]
    assert site == amb.mod.renderizar_nginx(_HOST).encode("utf-8")
    assert "clínicos".encode() in site


def test_ssh_sem_modo_texto_do_python(amb):
    assert amb.rodar("--aplicar-nginx", executar=True) == 0
    assert amb.chamadas_run
    for chamada in amb.chamadas_run:
        assert not chamada["text"]
        assert "encoding" not in chamada and "universal_newlines" not in chamada


def test_rodar_decodifica_saida_em_utf8_e_substitui_byte_invalido(monkeypatch):
    mod = _carregar()
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda args, **_kw: subprocess.CompletedProcess(args, 0, "Clássico ok".encode() + b"\x81", "erro é".encode()),
    )

    resp = mod._Servidor("~/.ssh/qion_deploy", _IP).rodar("echo ok")

    assert resp.returncode == 0
    assert resp.stdout == "Clássico ok\ufffd"
    assert resp.stderr == "erro é"


def test_erro_de_rede_ao_revogar_antigo_avisa_orfao_sem_traceback(amb, caplog):
    amb.excecao_delete_antigo = httpx.ConnectTimeout("lento")
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert "RECURSO ÓRFÃO" in caplog.text
    assert _CERT_ID_NOVO not in amb.deletes
    assert not any(_RESTAURA in c for c in amb.comandos())


def _leituras_de_serial(amb):
    comandos = amb.comandos()
    depois = comandos.index("systemctl reload nginx")
    return [c for c in comandos[depois:] if "openssl s_client" in c]


def test_timeout_no_envio_da_chave_restaura_e_revoga_o_novo(amb):
    amb.excecoes.append((f"cat > {_CHAVE}.novo", subprocess.TimeoutExpired("ssh", 120)))
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert any(_RESTAURA in c for c in amb.comandos())
    assert amb.deletes == [_CERT_ID_NOVO]


def test_ssh_ausente_no_planejamento_falha_sem_traceback_nem_emissao(amb):
    amb.excecoes.append(("echo ok", FileNotFoundError("ssh")))
    assert amb.rodar(executar=True) == 1
    assert amb.posts == []


def test_excecao_depois_da_emissao_fora_do_ssh_revoga_o_novo(amb, monkeypatch):
    def falha(_pem):
        raise RuntimeError("pem ilegivel")

    monkeypatch.setattr(amb.mod.x509, "load_pem_x509_certificate", falha)
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert amb.deletes == [_CERT_ID_NOVO]
    assert not any(c.startswith("cat >") or c.startswith("mv ") for c in amb.comandos())


def test_excecao_depois_do_backup_restaura_e_revoga_o_novo(amb, monkeypatch):
    original = amb.mod.renderizar_nginx
    chamadas = []

    def falha(hostname):
        chamadas.append(hostname)
        if len(chamadas) > 1:
            raise OSError("modelo ilegivel")
        return original(hostname)

    monkeypatch.setattr(amb.mod, "renderizar_nginx", falha)
    assert amb.rodar("--aplicar-nginx", "--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert any(_RESTAURA in c for c in amb.comandos())
    assert amb.deletes == [_CERT_ID_NOVO]


def test_serial_certo_na_terceira_leitura_conclui_sem_restaurar(amb):
    amb.leituras_com_serial_errado = 2
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 0
    assert len(_leituras_de_serial(amb)) == 3
    assert len(amb.dormidas) == 2
    assert not any(_RESTAURA in c for c in amb.comandos())
    assert amb.deletes == [_CERT_ID_ANTIGO]


def test_serial_sempre_errado_esgota_tentativas_restaura_e_revoga_o_novo(amb):
    amb.serial_errado = True
    assert amb.rodar("--revogar-anterior", _CERT_ID_ANTIGO, executar=True) == 1
    assert len(_leituras_de_serial(amb)) == amb.mod._TENTATIVAS_SERIAL
    assert len(amb.dormidas) == amb.mod._TENTATIVAS_SERIAL - 1
    assert any(_RESTAURA in c for c in amb.comandos())
    assert amb.deletes == [_CERT_ID_NOVO]


class _ServidorFalso:
    def __init__(self, seriais):
        self._seriais = list(seriais)

    def certificado_servido(self, hostname):
        return {"serial": format(self._seriais.pop(0), "X")}


def test_conferir_serial_devolve_true_na_primeira_leitura_certa(amb):
    assert amb.mod._conferir_serial(_ServidorFalso([7]), _HOST, 7) is True
    assert amb.dormidas == []


def test_conferir_serial_devolve_false_depois_de_esgotar(amb):
    tentativas = amb.mod._TENTATIVAS_SERIAL
    assert amb.mod._conferir_serial(_ServidorFalso([1] * tentativas), _HOST, 7) is False
    assert len(amb.dormidas) == tentativas - 1


# Item 19.81: o tempo-limite da leitura fica no servidor, e a falha não se confunde com certificado ilegível.
def test_leitura_do_certificado_servido_tem_tempo_limite_no_servidor(amb):
    amb.mod._Servidor("~/.ssh/k", _IP).certificado_servido(_HOST)
    assert "timeout 15 openssl s_client" in amb.comandos()[-1]


def test_tempo_esgotado_na_leitura_do_certificado_volta_como_falha(amb):
    amb.codigo_s_client = 124
    assert amb.mod._Servidor("~/.ssh/k", _IP).certificado_servido(_HOST) == {
        "falha": "o servidor não respondeu na 443 em 15 s"
    }


def test_ssh_sem_resposta_na_leitura_do_certificado_volta_como_falha(amb):
    amb.ssh_falha = True
    assert amb.mod._Servidor("~/.ssh/k", _IP).certificado_servido(_HOST) == {"falha": "o SSH não respondeu"}


def test_certificado_ilegivel_volta_sem_campos(amb):
    amb.codigo_s_client = 1
    assert amb.mod._Servidor("~/.ssh/k", _IP).certificado_servido(_HOST) == {}


def test_planejamento_mostra_o_certificado_nao_lido(amb, capsys):
    amb.codigo_s_client = 124
    amb.rodar()
    assert "certificado servido hoje: não lido (o servidor não respondeu na 443 em 15 s)" in capsys.readouterr().out


def _inventario_mod():
    spec = importlib.util.spec_from_file_location(
        "inventario_certificados", _RAIZ / "deploy" / "inventario_certificados.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _semear_inventario(amb, cert_id="cert-velho"):
    inv = _inventario_mod()
    pem_velho, _ = amb.mod.origin_ca_cloudflare.gerar_autoassinado(_HOST, validade_dias=5)
    dados = {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    entrada = inv.entrada_origin_ca(_HOST, cert_id, pem_velho, "digitalocean", "qion", "100000001", "qion-app")
    inv.registrar_origin_ca(dados, entrada)
    inv.gravar(amb.inventario, dados)
    return entrada


def test_execucao_feliz_atualiza_o_inventario_e_mantem_o_resto(amb, capsys):
    antiga = _semear_inventario(amb)
    assert amb.rodar(executar=True) == 0
    atual = json.loads(amb.inventario.read_text(encoding="utf-8"))["origin_ca"][0]
    cert = x509.load_pem_x509_certificate(amb.cert_pem.encode())
    assert atual["cert_id"] == _CERT_ID_NOVO and atual["serial"] == format(cert.serial_number, "X")
    assert atual["expira_em"] == cert.not_valid_after_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    for campo in ("provedor", "conta", "instancia", "nome_instancia"):
        assert atual[campo] == antiga[campo]
    saida = capsys.readouterr().out
    assert "INVENTÁRIO NÃO ATUALIZADO" not in saida and "Anote hostname" not in saida


@pytest.mark.parametrize("com_arquivo", [False, True])
def test_execucao_sem_entrada_nao_grava_e_avisa(amb, capsys, com_arquivo):
    if com_arquivo:
        _inventario_mod().gravar(amb.inventario, {"versao": 1, "origin_ca": [], "custom_hostnames": []})
    assert amb.rodar(executar=True) == 0
    saida = capsys.readouterr().out
    assert "INVENTÁRIO NÃO ATUALIZADO" in saida and "registrar-origin-ca" in saida
    assert amb.inventario.exists() == com_arquivo
    if com_arquivo:
        assert json.loads(amb.inventario.read_text(encoding="utf-8"))["origin_ca"] == []


def test_execucao_que_falha_nao_toca_o_inventario(amb):
    _semear_inventario(amb)
    antes = amb.inventario.read_bytes()
    amb.nginx_depois_ok = False
    assert amb.rodar(executar=True) == 1
    assert amb.inventario.read_bytes() == antes


def test_inventario_corrompido_so_avisa_e_nao_muda_o_codigo_de_saida(amb, capsys):
    amb.inventario.parent.mkdir(parents=True)
    amb.inventario.write_text("{quebrado", encoding="utf-8")
    assert amb.rodar(executar=True) == 0
    assert "INVENTÁRIO NÃO ATUALIZADO" in capsys.readouterr().out


def _servidor_com_codigos(monkeypatch, mod, codigos, chamadas, dormidas):
    def _run(args, **_kw):
        chamadas.append(args)
        return subprocess.CompletedProcess(args, codigos[len(chamadas) - 1], b"", b"falha")

    monkeypatch.setattr(mod.subprocess, "run", _run)
    monkeypatch.setattr(mod.time, "sleep", dormidas.append)


def test_ssh_desiste_da_conexao_em_15_s(monkeypatch):
    mod = _carregar()
    chamadas, dormidas = [], []
    _servidor_com_codigos(monkeypatch, mod, [0], chamadas, dormidas)

    mod._Servidor("~/.ssh/qion_deploy", _IP).rodar("echo ok")

    argv = chamadas[0]
    assert "ConnectTimeout=15" in argv
    assert argv[argv.index("ConnectTimeout=15") - 1] == "-o"


def test_leitura_com_255_tenta_de_novo_uma_vez(monkeypatch):
    mod = _carregar()
    chamadas, dormidas = [], []
    _servidor_com_codigos(monkeypatch, mod, [255, 0], chamadas, dormidas)

    resp = mod._Servidor("~/.ssh/qion_deploy", _IP, tentativas=2).rodar("echo ok")

    assert resp.returncode == 0
    assert len(chamadas) == 2
    assert dormidas == [5]


def test_leitura_que_falha_por_outro_codigo_nao_tenta_de_novo(monkeypatch):
    mod = _carregar()
    chamadas, dormidas = [], []
    _servidor_com_codigos(monkeypatch, mod, [1, 0], chamadas, dormidas)

    resp = mod._Servidor("~/.ssh/qion_deploy", _IP, tentativas=2).rodar("echo ok")

    assert resp.returncode == 1
    assert len(chamadas) == 1
    assert dormidas == []


def test_instalador_nao_repete_comando_que_falha(monkeypatch):
    mod = _carregar()
    chamadas, dormidas = [], []
    _servidor_com_codigos(monkeypatch, mod, [255, 255], chamadas, dormidas)

    resp = mod._Servidor("~/.ssh/qion_deploy", _IP).rodar("echo ok")

    assert resp.returncode == 255
    assert len(chamadas) == 1


def test_motivo_ssh_e_a_ultima_linha_sem_o_ip():
    mod = _carregar()
    erro = (
        f"Warning: Permanently added '{_IP}' (ED25519) to the list of known hosts.\n"
        f"ssh: connect to host {_IP} port 22: Connection timed out\n"
    )
    resp = subprocess.CompletedProcess([], 255, "", erro)

    assert mod.motivo_ssh(resp, _IP) == "ssh: connect to host <ip> port 22: Connection timed out"


def test_motivo_ssh_sem_mensagem():
    mod = _carregar()
    assert mod.motivo_ssh(subprocess.CompletedProcess([], 255, "", ""), _IP) == "sem mensagem do ssh"


# Item 24.118 do Backlog QiON: com --aplicar-nginx, o site vai para sites-available, é ativado e o padrão sai.
def test_aplicar_nginx_grava_e_ativa_o_site_e_remove_o_site_padrao(amb):
    assert amb.rodar("--aplicar-nginx", executar=True) == 0
    troca = next(c for c in amb.comandos() if c.startswith("mv "))
    assert troca.split(" && ")[-5:] == [
        f"mv {_SITE}.novo {_SITE}",
        f"chmod 0644 {_SITE}",
        f"chown root:root {_SITE}",
        f"ln -sf {_SITE} /etc/nginx/sites-enabled/qion",
        "rm -f /etc/nginx/sites-enabled/default",
    ]


# Item 24.118 do Backlog QiON: na volta, o link do site só sai se não havia site antes da troca.
def test_aplicar_nginx_que_falha_tira_o_link_do_site_so_sem_site_anterior(amb):
    amb.nginx_depois_ok = False
    assert amb.rodar("--aplicar-nginx", executar=True) == 1
    restaura = next(c for c in amb.comandos() if _RESTAURA in c)
    volta = r"\[ -e /root/backup-origin-ca-\d{14}/qion \] \|\| rm -f /etc/nginx/sites-enabled/qion$"
    assert re.search(volta, restaura)
