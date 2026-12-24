from pathlib import Path

_PS1 = Path(__file__).parent.parent.parent / "deploy" / "preparar-nova-maquina.ps1"


def _linhas():
    return _PS1.read_text(encoding="utf-8").splitlines()


def test_sem_projectroot_usa_o_repositorio_em_que_o_script_esta():
    linhas = _linhas()

    assert "    [string]$ProjectRoot," in linhas
    padrao = linhas.index("if (-not $ProjectRoot) { $ProjectRoot = Split-Path -Parent $PSScriptRoot }")
    assert padrao < linhas.index('$envPath = Join-Path $ProjectRoot ".env"')


def test_vpsip_nao_e_parametro_mandatory():
    assert "    [Parameter(Mandatory = $true)][string]$VpsIp," not in _linhas()
    assert "    [string]$VpsIp," in _linhas()


def test_vpsip_obrigatorio_so_sem_pular_ssh():
    linhas = _linhas()
    assert "if (-not $PularSsh -and [string]::IsNullOrWhiteSpace($VpsIp)) {" in linhas
    assert "    exit 2" in linhas


def test_exemplo_com_pular_ssh_sem_vpsip():
    assert "    .\\deploy\\preparar-nova-maquina.ps1 -PularSsh" in _linhas()
