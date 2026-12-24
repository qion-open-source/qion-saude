from pathlib import Path

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "enviar-codigo.ps1"


def _texto():
    return _SCRIPT.read_text(encoding="utf-8")


def test_sem_localdir_envia_o_repositorio_em_que_o_script_esta():
    linhas = _texto().splitlines()

    assert "    [string]$LocalDir," in linhas
    padrao = linhas.index('if (-not $LocalDir) { $LocalDir = "$(Split-Path -Parent $PSScriptRoot)/" }')
    assert padrao < linhas.index("$localDirMsys = ConvertTo-MsysPath $LocalDir")


def test_envio_de_rotina_grava_dono_qion():
    assert "$argsDono = @('--chown=qion:qion')" in _texto()


def test_primeiro_envio_nao_leva_o_dono_da_maquina_de_origem():
    texto = _texto()

    assert "[switch]$PrimeiroEnvio" in texto
    assert "$argsDono = @('--no-owner', '--no-group')" in texto


def test_rsync_recebe_os_argumentos_de_dono():
    assert "rsync -az @argsDono @argsApagar @argsExclusoes `" in _texto()


def test_envio_apaga_o_que_saiu_do_codigo_e_protege_o_que_so_existe_no_servidor():
    texto = _texto()

    assert "$argsApagar = @('--delete-after', '--filter=P /.*', '--filter=P /venv/')" in texto
    assert "'--exclude=.env'," in texto
    assert "'--exclude=data/'," in texto
    assert "--delete-excluded" not in texto


def test_lista_o_que_vai_apagar_antes_do_envio_de_verdade():
    texto = _texto()

    posicao_ensaio = texto.find("$ensaio = rsync -n -az --itemize-changes @argsDono @argsApagar @argsExclusoes")
    posicao_envio = texto.find("rsync -az @argsDono")

    assert -1 < posicao_ensaio < posicao_envio
    assert "$_.StartsWith('*deleting')" in texto


def test_reinicio_confere_o_segredo_de_sessao_antes_do_restart():
    texto = _texto()

    posicao_conferencia = texto.find("/opt/qion/deploy/conferir_segredo_de_sessao.py")
    posicao_restart = texto.find("systemctl restart qion")

    assert -1 < posicao_conferencia < posicao_restart
    assert '"/opt/qion/.env && systemctl restart qion && systemctl status qion --no-pager")' in texto
    assert texto.count("systemctl restart qion") == 1
