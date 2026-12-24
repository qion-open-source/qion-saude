import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "prova_provisionamento_vultr.py"
_spec = importlib.util.spec_from_file_location("prova_provisionamento_vultr", _MODULO_PATH)
prova = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prova)

_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAchave1"
_CHAVE_VULTR_TESTE = "vultr-chave-secreta-de-teste"


_DIAGNOSTICO_COMANDOS = (
    ("cloud_init_status", "cloud-init status --long"),
    ("cloud_init_versao", "cloud-init --version"),
    ("user_data_recebido", "cd /var/lib/cloud/instance && wc -c < user-data.txt; sha256sum user-data.txt"),
    ("usuario_qion", "id qion"),
    ("arvore_opt", "ls -la /opt /opt/qion /opt/qion-ssh"),
    ("scripts_runcmd", "ls -la /var/lib/cloud/instance/scripts"),
    ("saida_cloud_init", "tail -n 80 /var/log/cloud-init-output.log"),
    ("erros_cloud_init", "grep -iE 'warning|error|traceback|fail' /var/log/cloud-init.log | tail -n 40"),
    ("schema", "cloud-init schema --system 2>&1 | tail -n 20"),
)

_CMD_ERRO_CLOUD_INIT = (
    "if test -r /var/log/cloud-init-output.log; then grep -c 'QION:' /var/log/cloud-init-output.log || true; "
    "else echo AUSENTE; fi"
)

_CMD_ESTADO_PROVISIONAMENTO = (
    "if test -f /var/lib/qion/provisionamento-concluido; then echo CONCLUIDO; "
    "elif grep -qs 'QION:' /var/log/cloud-init-output.log "
    "|| grep -qs 'config-scripts-user: FAIL' /var/log/cloud-init.log; then echo FALHOU; "
    "else echo AGUARDANDO; fi"
)
_CMD_FALHA_SCRIPTS_USER = (
    "if test -r /var/log/cloud-init.log; then grep -c 'config-scripts-user: FAIL' /var/log/cloud-init.log "
    "|| true; else echo AUSENTE; fi"
)

_RESULTADOS_SSH_OK = {
    "true": subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    "cloud-init status --wait": subprocess.CompletedProcess([], 0, stdout="status: done", stderr=""),
    "test -d /opt/qion/.git": subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    "sudo -u qion git -C /opt/qion describe --tags": subprocess.CompletedProcess([], 0, stdout="v1.53.0\n", stderr=""),
    "systemctl is-active qion": subprocess.CompletedProcess([], 0, stdout="active\n", stderr=""),
    "nginx -t": subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    "ufw status": subprocess.CompletedProcess(
        [],
        0,
        stdout=(
            "Status: active\n\nTo                         Action      From\n"
            "22/tcp                     ALLOW       Anywhere\n"
            "443/tcp                    ALLOW       173.245.48.0/20            # cloudflare\n"
            "443/tcp                    ALLOW       2400:cb00::/32             # cloudflare\n"
        ),
        stderr="",
    ),
    "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/": subprocess.CompletedProcess(
        [], 0, stdout="200", stderr=""
    ),
    _CMD_ERRO_CLOUD_INIT: subprocess.CompletedProcess([], 0, stdout="0\n", stderr=""),
    _CMD_ESTADO_PROVISIONAMENTO: subprocess.CompletedProcess([], 0, stdout="CONCLUIDO\n", stderr=""),
    _CMD_FALHA_SCRIPTS_USER: subprocess.CompletedProcess([], 0, stdout="0\n", stderr=""),
    **{comando: subprocess.CompletedProcess([], 0, stdout="ok", stderr="") for _nome, comando in _DIAGNOSTICO_COMANDOS},
}


def _preparar(
    monkeypatch,
    tmp_path,
    *,
    criar_erro=None,
    aguardar_erro=None,
    ssh_resultados=None,
    destruir_confirma=True,
    remover_confirma=True,
    verificar_permissoes=None,
    proibir_emitir_certificado=True,
):
    dk = prova.deploy_key_github
    va = prova.vultr_api
    cp = prova.contas_provedor
    oc = prova.origin_ca_cloudflare

    monkeypatch.setattr(prova, "_DEPLOY_DIR", tmp_path)

    eventos = []

    monkeypatch.setattr(cp, "carregar_conta", lambda _c: {"PROVEDOR": "vultr", "VULTR_API_KEY": _CHAVE_VULTR_TESTE})
    permissoes_padrao = {"/instances": 200, "/ssh-keys": 200, "/plans": 200, "/snapshots": 200}
    monkeypatch.setattr(va, "verificar_permissoes", lambda *_a, **_k: verificar_permissoes or permissoes_padrao)
    monkeypatch.setattr(va, "preco_hora_plano", lambda *_a, **_k: 12.0 / 672)
    monkeypatch.setattr(va, "resolver_chave_ssh", lambda *_a, **_k: "ssh-key-id-teste")
    monkeypatch.setattr(
        va, "resolver_regiao_plano", lambda _chave, regiao, plano, planos=None: (regiao or "sao", plano or "vc2-1c-2gb")
    )
    monkeypatch.setattr(
        va, "listar_planos", lambda *_a, **_k: [{"id": "vc2-1c-2gb", "ram": 2048, "monthly_cost": 12.0}]
    )

    if proibir_emitir_certificado:

        def _emitir_proibido(*_a, **_k):
            raise AssertionError("emitir_certificado (Cloudflare) não deveria ser chamado pela prova")

        monkeypatch.setattr(oc, "emitir_certificado", _emitir_proibido)

    def _criar(_chave, **kwargs):
        eventos.append(("criar", kwargs))
        if criar_erro:
            raise criar_erro
        return "instance-id-teste"

    monkeypatch.setattr(va, "criar_instancia", _criar)

    def _aguardar(_chave, _instance_id, **_kwargs):
        eventos.append(("aguardar",))
        if aguardar_erro:
            raise aguardar_erro
        return "203.0.113.10"

    monkeypatch.setattr(va, "aguardar_instancia", _aguardar)

    def _destruir(_chave, instance_id):
        eventos.append(("destruir", instance_id))
        return destruir_confirma

    monkeypatch.setattr(va, "destruir_instancia", _destruir)

    monkeypatch.setattr(dk, "gerar_par_chave", lambda nome: ("privada-fake-teste", f"publica-fake {nome}"))
    monkeypatch.setattr(dk, "known_hosts_github", lambda _cliente: _KNOWN_HOSTS)

    def _registrar(_repo, titulo, _publica):
        eventos.append(("registrar", titulo))
        return 4242

    def _remover(_repo, key_id):
        eventos.append(("remover", key_id))
        return remover_confirma

    monkeypatch.setattr(dk, "registrar_deploy_key", _registrar)
    monkeypatch.setattr(dk, "remover_deploy_key", _remover)

    resultados_ssh = ssh_resultados if ssh_resultados is not None else _RESULTADOS_SSH_OK

    def _run_falso(cmd, **_kwargs):
        comando = cmd[-1]
        if comando not in resultados_ssh:
            raise AssertionError(f"comando SSH não mapeado no teste: {comando!r}")
        resultado = resultados_ssh[comando]
        if isinstance(resultado, BaseException):
            raise resultado
        return resultado

    monkeypatch.setattr(prova.subprocess, "run", _run_falso)

    return eventos


def _argv(chave_ssh, *, executar=True, teto_usd=0.50, snapshot_id=None, regiao="sao", tamanho="vc2-1c-2gb"):
    argv = [
        "prova_provisionamento_vultr.py",
        "--conta",
        "clienteteste",
        "--release-tag",
        "v1.53.0",
    ]
    if regiao:
        argv += ["--regiao", regiao]
    if tamanho:
        argv += ["--tamanho", tamanho]
    argv += [
        "--teto-usd",
        str(teto_usd),
        "--duracao-max-min",
        "45",
        "--chave-ssh",
        str(chave_ssh),
    ]
    if snapshot_id:
        argv += ["--snapshot-id", snapshot_id]
    if executar:
        argv.append("--executar")
    return argv


def test_aguardar_ssh_pronto_retorna_na_primeira_tentativa_ok(monkeypatch):
    monkeypatch.setattr(
        prova.subprocess, "run", lambda *_a, **_k: subprocess.CompletedProcess([], 0, stdout="", stderr="")
    )
    sonos = []

    prova._aguardar_ssh_pronto("203.0.113.10", "chave", "known_hosts", tentativas=3, dormir=sonos.append)

    assert sonos == []


def test_aguardar_ssh_pronto_tenta_de_novo_apos_recusa_de_conexao(monkeypatch):
    respostas = [
        subprocess.CompletedProcess([], 255, stdout="", stderr="Connection refused"),
        subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    ]
    monkeypatch.setattr(prova.subprocess, "run", lambda *_a, **_k: respostas.pop(0))
    sonos = []

    prova._aguardar_ssh_pronto("203.0.113.10", "chave", "known_hosts", tentativas=3, dormir=sonos.append)

    assert sonos == [prova._SSH_RETRY_INTERVAL_S]
    assert respostas == []


def test_aguardar_ssh_pronto_tolera_timeout_do_subprocess(monkeypatch):
    respostas = [
        subprocess.TimeoutExpired(cmd=["ssh"], timeout=10),
        subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    ]

    def _run_falso(*_a, **_k):
        resultado = respostas.pop(0)
        if isinstance(resultado, BaseException):
            raise resultado
        return resultado

    monkeypatch.setattr(prova.subprocess, "run", _run_falso)
    sonos = []

    prova._aguardar_ssh_pronto("203.0.113.10", "chave", "known_hosts", tentativas=3, dormir=sonos.append)

    assert sonos == [prova._SSH_RETRY_INTERVAL_S]


def test_aguardar_ssh_pronto_esgota_tentativas_levanta_erro(monkeypatch):
    monkeypatch.setattr(
        prova.subprocess,
        "run",
        lambda *_a, **_k: subprocess.CompletedProcess([], 255, stdout="", stderr="Connection refused"),
    )
    sonos = []

    with pytest.raises(prova.ProvaError):
        prova._aguardar_ssh_pronto("203.0.113.10", "chave", "known_hosts", tentativas=2, dormir=sonos.append)

    assert sonos == [prova._SSH_RETRY_INTERVAL_S, prova._SSH_RETRY_INTERVAL_S]


def test_planejamento_sem_executar_nao_chama_criar_instancia(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=False))

    assert prova.main() == 0
    assert eventos == []


def test_planejamento_custo_acima_do_teto_impede_criacao(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=True, teto_usd=0.00001))

    assert prova.main() == 1
    assert eventos == []


def test_planejamento_permissao_403_impede_criacao(monkeypatch, tmp_path):
    permissoes = {"/instances": 403, "/ssh-keys": 200, "/plans": 200, "/snapshots": 200}
    eventos = _preparar(monkeypatch, tmp_path, verificar_permissoes=permissoes)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=True))

    assert prova.main() == 1
    assert eventos == []


def test_executar_nome_instancia_termina_em_prova_nunca_em_qion(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 0
    nome = next(kwargs["nome"] for tipo, kwargs in eventos if tipo == "criar")
    assert nome.endswith("-prova")
    assert not nome.endswith("-qion")


def test_executar_nunca_chama_cloudflare_e_cloud_init_usa_autoassinado(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path)
    pc = prova.provisionamento_comum
    gerar_real = pc.gerar_cloud_init
    capturado = {}

    def _gerar_espiado(*args, **kwargs):
        capturado["conteudo"] = gerar_real(*args, **kwargs)
        return capturado["conteudo"]

    monkeypatch.setattr(pc, "gerar_cloud_init", _gerar_espiado)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 0
    assert eventos  # criar/aguardar/destruir rodaram — emitir_certificado nunca foi chamado (senão levantaria)
    assert "BEGIN CERTIFICATE" in capturado["conteudo"]
    assert "BEGIN PRIVATE KEY" in capturado["conteudo"]


def test_executar_limpeza_roda_quando_verificacao_falha(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados["systemctl is-active qion"] = subprocess.CompletedProcess([], 0, stdout="inactive\n", stderr="")
    eventos = _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert ("destruir", "instance-id-teste") in eventos
    assert ("remover", 4242) in eventos


def test_executar_limpeza_roda_quando_ssh_levanta_excecao(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados["nginx -t"] = subprocess.TimeoutExpired(cmd=["ssh"], timeout=30)
    eventos = _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert ("destruir", "instance-id-teste") in eventos
    assert ("remover", 4242) in eventos


def test_executar_limpeza_roda_quando_aguardar_instancia_estoura(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path, aguardar_erro=prova.vultr_api.VultrError("estourou"))
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert ("destruir", "instance-id-teste") in eventos
    assert ("remover", 4242) in eventos


def test_executar_saida_2_com_recurso_orfao_quando_destruicao_nao_confirmada(monkeypatch, tmp_path, capsys):
    _eventos = _preparar(monkeypatch, tmp_path, destruir_confirma=False)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 2
    saida = capsys.readouterr().out
    assert "RECURSO ÓRFÃO" in saida
    assert "instance-id-teste" in saida


def test_executar_relatorio_sem_ip_nem_chave(monkeypatch, tmp_path):
    _eventos = _preparar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 0
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    assert len(relatorios) == 1
    texto = relatorios[0].read_text(encoding="utf-8")
    dados = json.loads(texto)

    assert "203.0.113.10" not in texto
    assert _CHAVE_VULTR_TESTE not in texto
    assert "privada-fake-teste" not in texto
    assert dados["instance_id"] == "instance-id-teste"
    assert dados["limpeza"]["instancia_destruida"] is True
    assert "cloud_init_apagado" not in dados["limpeza"]
    assert dados["origin_ca"] == "autoassinado"


def test_planejamento_escolha_automatica_usa_resolver_regiao_plano(monkeypatch, tmp_path, capsys):
    eventos = _preparar(monkeypatch, tmp_path)
    va = prova.vultr_api
    monkeypatch.setattr(va, "resolver_regiao_plano", lambda *_a, **_k: ("scl", "vc2-1c-2gb"))
    monkeypatch.setattr(
        va, "listar_planos", lambda *_a, **_k: [{"id": "vc2-1c-2gb", "ram": 2048, "monthly_cost": 12.0}]
    )
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=False, regiao="", tamanho=""))

    assert prova.main() == 0
    saida = capsys.readouterr().out
    assert "regiao: scl" in saida
    assert "plano_vultr: vc2-1c-2gb" in saida
    assert "escolha: automática (sao → scl → mia)" in saida
    assert eventos == []


def test_teto_padrao_e_cinco_centavos():
    assert prova._TETO_USD_PADRAO == 0.05


def test_planejamento_lista_planos_uma_vez(monkeypatch, tmp_path, capsys):
    _preparar(monkeypatch, tmp_path)
    va = prova.vultr_api
    listagens = []
    recebidos = {}

    def _listar(*_a, **_k):
        listagens.append(1)
        return [{"id": "vc2-1c-2gb", "ram": 2048, "monthly_cost": 12.0}]

    def _resolver(_chave, regiao, plano, planos=None):
        recebidos["planos"] = planos
        return "sao", "vc2-1c-2gb"

    def _preco_proibido(*_a, **_k):
        raise AssertionError("preco_hora_plano lista planos de novo")

    monkeypatch.setattr(va, "listar_planos", _listar)
    monkeypatch.setattr(va, "resolver_regiao_plano", _resolver)
    monkeypatch.setattr(va, "preco_hora_plano", _preco_proibido)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=False, regiao="", tamanho=""))

    assert prova.main() == 0
    assert len(listagens) == 1
    assert recebidos["planos"] is not None
    saida = capsys.readouterr().out
    assert "ram_mb: 2048" in saida
    assert "custo estimado: US$ 0.0179" in saida


def test_planejamento_tamanho_indisponivel_sai_1_sem_criar(monkeypatch, tmp_path):
    eventos = _preparar(monkeypatch, tmp_path)
    va = prova.vultr_api

    def _resolver(_chave, regiao, plano, planos=None):
        raise va.VultrError(f"Plano {plano!r} não disponível na região {regiao!r}.")

    monkeypatch.setattr(va, "resolver_regiao_plano", _resolver)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh", executar=True, regiao="sao", tamanho="vc2-6c-16gb"))

    assert prova.main() == 1
    assert eventos == []


def test_sem_erro_cloud_init_falso_quando_log_ausente(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados[_CMD_ERRO_CLOUD_INIT] = subprocess.CompletedProcess([], 0, stdout="AUSENTE\n", stderr="")
    _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    assert len(relatorios) == 1
    dados = json.loads(relatorios[0].read_text(encoding="utf-8"))
    assert dados["verificacoes"]["sem_erro_cloud_init"]["ok"] is False


def test_diagnostico_e_user_data_no_relatorio_quando_verificacao_falha(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados["systemctl is-active qion"] = subprocess.CompletedProcess([], 0, stdout="inactive\n", stderr="")
    _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    dados = json.loads(relatorios[0].read_text(encoding="utf-8"))

    assert "diagnostico" in dados
    assert set(dados["diagnostico"].keys()) == {nome for nome, _comando in _DIAGNOSTICO_COMANDOS}
    for entrada in dados["diagnostico"].values():
        assert "rc" in entrada
        assert "saida" in entrada

    assert "user_data" in dados
    assert "bytes" in dados["user_data"]
    assert "sha256" in dados["user_data"]
    assert dados["user_data"]["bytes"] > 0
    assert len(dados["user_data"]["sha256"]) == 64


def test_diagnostico_ausente_quando_todas_verificacoes_ok(monkeypatch, tmp_path):
    _preparar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 0
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    dados = json.loads(relatorios[0].read_text(encoding="utf-8"))
    assert "diagnostico" not in dados
    assert "status" in dados["verificacoes"]["cloud_init_terminou"]


def test_diagnostico_redige_ip_e_linhas_sensiveis(monkeypatch, tmp_path):
    saida_suja = "conectado a 203.0.113.50\nprivate key: nao-deveria-aparecer\nTOKEN=abc123\nlinha normal\n"
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados["systemctl is-active qion"] = subprocess.CompletedProcess([], 0, stdout="inactive\n", stderr="")
    for _nome, comando in _DIAGNOSTICO_COMANDOS:
        resultados[comando] = subprocess.CompletedProcess([], 0, stdout=saida_suja, stderr="")
    _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    texto = relatorios[0].read_text(encoding="utf-8")

    assert "203.0.113.50" not in texto
    assert "nao-deveria-aparecer" not in texto
    assert "abc123" not in texto
    assert "<linha redigida>" in texto
    assert "linha normal" in texto


def test_diagnostico_comando_com_excecao_vira_erro_sem_impedir_limpeza(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados["systemctl is-active qion"] = subprocess.CompletedProcess([], 0, stdout="inactive\n", stderr="")
    primeiro_nome, primeiro_comando = _DIAGNOSTICO_COMANDOS[0]
    resultados[primeiro_comando] = subprocess.TimeoutExpired(cmd=["ssh"], timeout=30)
    eventos = _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert ("destruir", "instance-id-teste") in eventos
    assert ("remover", 4242) in eventos

    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    dados = json.loads(relatorios[0].read_text(encoding="utf-8"))
    assert "diagnostico" in dados
    assert "erro" in dados["diagnostico"].get(primeiro_nome, {})


def test_prova_nunca_chama_api_da_cloudflare_no_codigo():
    # A prova importa origin_ca_cloudflare só por gerar_autoassinado/hostname_interno (sem rede);
    # nunca chama a API da Cloudflare (api.cloudflare.com) nem emitir_certificado/custom_hostname.
    fonte = _MODULO_PATH.read_text(encoding="utf-8")
    assert "api.cloudflare.com" not in fonte
    assert "custom_hostname" not in fonte.lower()
    assert "emitir_certificado" not in fonte
    assert "carregar_cloudflare" not in fonte


def _ssh(stdout):
    return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")


def _relatorio(tmp_path):
    relatorios = list(tmp_path.glob("_gerado_prova-*.json"))
    return json.loads(relatorios[0].read_text(encoding="utf-8"))


def test_marcador_da_prova_igual_ao_do_template():
    assert prova._MARCADOR_PROVISIONAMENTO == "/var/lib/qion/provisionamento-concluido"
    template = Path(__file__).parent.parent.parent / "deploy" / "cloud-init-cliente.yaml.tmpl"
    assert "/var/lib/qion/provisionamento-concluido" in template.read_text(encoding="utf-8")


def _aguardar(monkeypatch, estados, inicio, duracao_max_min=45):
    consultas = []
    sonos = []

    def _ssh_falso(comando, *_a, **_k):
        consultas.append(comando)
        return _ssh(next(estados) + "\n")

    monkeypatch.setattr(prova, "_rodar_ssh", _ssh_falso)
    monkeypatch.setattr(prova.time, "sleep", sonos.append)
    resultado = prova._aguardar_provisionamento("203.0.113.10", "chave", "known_hosts", inicio, duracao_max_min)
    return resultado, consultas, sonos


def test_aguardar_provisionamento_espera_ate_concluir(monkeypatch):
    inicio = prova.datetime.datetime.now(prova.datetime.UTC)
    resultado, consultas, sonos = _aguardar(monkeypatch, iter(["AGUARDANDO", "CONCLUIDO"]), inicio)
    assert resultado == "CONCLUIDO"
    assert len(consultas) == 2
    assert len(sonos) == 1


def test_aguardar_provisionamento_para_na_falha(monkeypatch):
    inicio = prova.datetime.datetime.now(prova.datetime.UTC)
    resultado, _consultas, sonos = _aguardar(monkeypatch, iter(["FALHOU"]), inicio)
    assert resultado == "FALHOU"
    assert sonos == []


def test_aguardar_provisionamento_tempo_esgotado(monkeypatch):
    inicio = prova.datetime.datetime.now(prova.datetime.UTC) - prova.datetime.timedelta(hours=2)
    resultado, consultas, sonos = _aguardar(monkeypatch, iter(["AGUARDANDO"] * 5), inicio, duracao_max_min=45)
    assert resultado == "TEMPO_ESGOTADO"
    assert len(consultas) <= 1
    assert sonos == []


def test_executar_falha_quando_provisionamento_nao_conclui(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados[_CMD_ESTADO_PROVISIONAMENTO] = _ssh("FALHOU\n")
    eventos = _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    dados = _relatorio(tmp_path)
    assert dados["verificacoes"].get("provisionamento_concluido", {}).get("ok") is False
    assert ("destruir", "instance-id-teste") in eventos
    assert ("remover", 4242) in eventos


def test_executar_falha_com_scripts_user_fail(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados[_CMD_FALHA_SCRIPTS_USER] = _ssh("1\n")
    _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert _relatorio(tmp_path)["verificacoes"].get("sem_falha_scripts_user", {}).get("ok") is False


def test_executar_falha_scripts_user_log_ausente(monkeypatch, tmp_path):
    resultados = dict(_RESULTADOS_SSH_OK)
    resultados[_CMD_FALHA_SCRIPTS_USER] = _ssh("AUSENTE\n")
    _preparar(monkeypatch, tmp_path, ssh_resultados=resultados)
    monkeypatch.setattr(sys, "argv", _argv(tmp_path / "chave-ssh"))

    assert prova.main() == 1
    assert _relatorio(tmp_path)["verificacoes"].get("sem_falha_scripts_user", {}).get("ok") is False


def test_rodar_ssh_le_saida_em_utf8(monkeypatch):
    capturado = {}

    def _run(cmd, **kwargs):
        capturado.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(prova.subprocess, "run", _run)
    prova._rodar_ssh("true", "203.0.113.10", Path("chave"), Path("known_hosts"), 30)
    assert capturado.get("encoding") == "utf-8"
    assert capturado.get("errors") == "replace"


def test_rodar_ssh_desiste_da_conexao_no_limite_da_espera(monkeypatch):
    chamadas = []

    def _run(cmd, **_kwargs):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(prova.subprocess, "run", _run)
    prova._rodar_ssh("true", "203.0.113.10", Path("chave"), Path("known_hosts"), 30)
    cmd = chamadas[0]
    assert "ConnectTimeout=10" in cmd
    assert cmd[cmd.index("ConnectTimeout=10") - 1] == "-o"


_CMD_RELEASE = "sudo -u qion git -C /opt/qion describe --tags"


def _verificacoes_com(monkeypatch, resultados_ssh):
    def _run_falso(cmd, **_kwargs):
        comando = cmd[-1]
        if comando not in resultados_ssh:
            raise AssertionError(f"comando SSH não mapeado no teste: {comando!r}")
        return resultados_ssh[comando]

    monkeypatch.setattr(prova.subprocess, "run", _run_falso)
    inicio = prova.datetime.datetime.now(prova.datetime.UTC)
    return prova._verificacoes("192.0.2.10", Path("chave"), Path("known_hosts"), inicio, 45, "v1.53.0")


def test_verificacao_release_roda_git_como_usuario_qion(monkeypatch):
    resultados = _verificacoes_com(monkeypatch, _RESULTADOS_SSH_OK)
    assert resultados["release_correta"]["ok"] is True
    assert resultados["release_correta"]["obtido"] == "v1.53.0"


def test_verificacao_release_registra_stderr_quando_git_falha(monkeypatch):
    erro_git = "fatal: detected dubious ownership in repository at '/opt/qion'\n"
    resultados_ssh = {
        **_RESULTADOS_SSH_OK,
        _CMD_RELEASE: subprocess.CompletedProcess([], 128, stdout="", stderr=erro_git),
    }
    resultados = _verificacoes_com(monkeypatch, resultados_ssh)
    assert resultados["release_correta"] == {
        "ok": False,
        "obtido": "",
        "erro": "fatal: detected dubious ownership in repository at '/opt/qion'",
    }


def test_verificacao_firewall_aceita_443_so_da_cloudflare(monkeypatch):
    resultados = _verificacoes_com(monkeypatch, _RESULTADOS_SSH_OK)
    assert resultados.get("firewall_https_cloudflare", {}).get("ok") is True
    assert resultados["firewall_https_cloudflare"]["regras_443"] == 2


def test_verificacao_firewall_falha_sem_regra_443(monkeypatch):
    resultados_ssh = {
        **_RESULTADOS_SSH_OK,
        "ufw status": subprocess.CompletedProcess(
            [], 0, stdout="Status: active\n\n22/tcp                     ALLOW       Anywhere\n", stderr=""
        ),
    }
    resultados = _verificacoes_com(monkeypatch, resultados_ssh)
    assert resultados.get("firewall_https_cloudflare", {}).get("ok") is False


def test_verificacao_firewall_falha_com_443_aberta_para_qualquer_origem(monkeypatch):
    resultados_ssh = {
        **_RESULTADOS_SSH_OK,
        "ufw status": subprocess.CompletedProcess(
            [], 0, stdout="Status: active\n\n443/tcp                    ALLOW       Anywhere\n", stderr=""
        ),
    }
    resultados = _verificacoes_com(monkeypatch, resultados_ssh)
    assert resultados.get("firewall_https_cloudflare", {}).get("ok") is False
