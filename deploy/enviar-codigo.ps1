<#
.SYNOPSIS
    QiON — Fase 3.2: envia o código da aplicação para o VPS de producao via rsync.
.DESCRIPTION
    Espelha docs/runbook_deploy_producao_beta.md (Fase 3.2).
    Tambem serve para atualizacoes posteriores (secao "Referencia: comandos de
    operacao diaria" do mesmo doc usa o mesmo comando).
    Requer rsync no PATH (Git Bash ou MSYS2: winget install msys2.msys2).
    -PrimeiroEnvio: so na Fase 3.2, antes do setup-vps.sh criar o usuario qion.
.EXAMPLE
    .\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10
    .\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10 -RestartServico
    .\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10 -RestartServico -PurgeCache
    .\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10 -PrimeiroEnvio
#>

param(
    [Parameter(Mandatory = $true)][string]$VpsIp,
    [string]$SshKey = "$env:USERPROFILE\.ssh\qion_deploy",
    [string]$RemoteDir = "/opt/qion/",
    [string]$LocalDir,
    [switch]$RestartServico,
    [switch]$PurgeCache,
    [switch]$PrimeiroEnvio
)

$ErrorActionPreference = "Stop"

# Sem -LocalDir, envia o repositorio em que este script esta (com a barra no fim, o rsync manda o conteudo).
if (-not $LocalDir) { $LocalDir = "$(Split-Path -Parent $PSScriptRoot)/" }

# rsync (MSYS2) roda o argumento de -e através de um shell POSIX — um caminho
# Windows com "C:\..." é mal-interpretado (dois-pontos vira spec de host remoto
# e as barras invertidas são engolidas pelo shell), por isso local dir e chave
# SSH precisam ir no formato /c/... antes de chegar ao rsync.
function ConvertTo-MsysPath([string]$Path) {
    $normalizado = $Path -replace '\\', '/'
    if ($normalizado -match '^([A-Za-z]):(.*)$') {
        return "/$($Matches[1].ToLower())$($Matches[2])"
    }
    return $normalizado
}

if (-not (Get-Command rsync -ErrorAction SilentlyContinue)) {
    $msys2Bin = "C:\msys64\usr\bin"
    if (Test-Path "$msys2Bin\rsync.exe") {
        $env:PATH = "$msys2Bin;$env:PATH"
    }
}

if (-not (Get-Command rsync -ErrorAction SilentlyContinue)) {
    Write-Error "rsync nao encontrado no PATH. Instale via 'winget install msys2.msys2' ou use Git Bash."
    exit 1
}

if (-not (Test-Path $SshKey)) {
    Write-Error "Chave SSH nao encontrada em $SshKey. Gere com ssh-keygen (Fase 2.2 do runbook_deploy_producao_beta.md)."
    exit 1
}

$localDirMsys = ConvertTo-MsysPath $LocalDir
$sshKeyMsys = ConvertTo-MsysPath $SshKey

# Envio de rotina: o codigo fica com o dono qion no servidor (sem isto, o rsync -a como root grava o
# uid da maquina de origem). No primeiro envio (Fase 3.2) o usuario qion ainda nao existe: o codigo
# chega como root e o setup-vps.sh faz o chown -R.
$argsDono = @('--chown=qion:qion')
if ($PrimeiroEnvio) {
    $argsDono = @('--no-owner', '--no-group')
}

# O envio apaga no servidor o que nao existe mais no codigo (--delete-after). As exclusoes e as regras "P"
# protegem do apagamento o que so existe la: .env, venv/, data/ e a pasta pessoal do qion (/.cache, /.config).
$argsApagar = @('--delete-after', '--filter=P /.*', '--filter=P /venv/')
$argsExclusoes = @(
    '--exclude=.env',
    '--exclude=*.pyc',
    '--exclude=__pycache__',
    '--exclude=.git',
    '--exclude=dist/',
    '--exclude=build/',
    '--exclude=data/',
    '--exclude=.venv/'
)

Write-Host "==> Arquivos que este envio apaga em root@${VpsIp}:${RemoteDir} (ensaio sem efeito):" -ForegroundColor Cyan
$ensaio = rsync -n -az --itemize-changes @argsDono @argsApagar @argsExclusoes -e "ssh -i $sshKeyMsys" $localDirMsys root@${VpsIp}:$RemoteDir
if ($LASTEXITCODE -ne 0) {
    Write-Error "ensaio do rsync falhou (exit code $LASTEXITCODE)."
    exit $LASTEXITCODE
}
$apagados = @($ensaio | Where-Object { $_.StartsWith('*deleting') })
if ($apagados.Count -eq 0) {
    Write-Host "nenhum"
} else {
    $apagados | ForEach-Object { Write-Host $_ }
}

Write-Host "==> Enviando codigo de $LocalDir para root@${VpsIp}:${RemoteDir}" -ForegroundColor Cyan

rsync -az @argsDono @argsApagar @argsExclusoes `
    -e "ssh -i $sshKeyMsys" `
    $localDirMsys `
    root@${VpsIp}:$RemoteDir

if ($LASTEXITCODE -ne 0) {
    Write-Error "rsync falhou (exit code $LASTEXITCODE)."
    exit $LASTEXITCODE
}

Write-Host "==> Codigo enviado com sucesso." -ForegroundColor Green

if ($RestartServico) {
    Write-Host "==> Reiniciando servico qion no VPS..." -ForegroundColor Cyan
    # Item 19.165: o codigo novo ja foi enviado; com o segredo de sessao recusado, para antes do restart.
    ssh -i $SshKey root@$VpsIp ("cd / && sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py " +
        "/opt/qion/.env && systemctl restart qion && systemctl status qion --no-pager")
    if ($LASTEXITCODE -ne 0) {
        Write-Error "conferencia do segredo de sessao ou restart falhou (exit code $LASTEXITCODE): veja a mensagem acima."
        exit $LASTEXITCODE
    }
}

if ($PurgeCache) {
    if (-not $env:CF_API_TOKEN -or -not $env:CF_ZONE_ID) {
        Write-Error "CF_API_TOKEN e/ou CF_ZONE_ID nao definidos no ambiente. Gere um token com escopo Zone -> Cache Purge -> Purge para a zona qion.site e exporte as duas variaveis antes de usar -PurgeCache."
        exit 1
    }
    Write-Host "==> Purgando cache Cloudflare (zona qion.site)..." -ForegroundColor Cyan
    $resp = Invoke-RestMethod -Method Post `
        -Uri "https://api.cloudflare.com/client/v4/zones/$env:CF_ZONE_ID/purge_cache" `
        -Headers @{ Authorization = "Bearer $env:CF_API_TOKEN"; "Content-Type" = "application/json" } `
        -Body '{"purge_everything":true}'
    if (-not $resp.success) {
        Write-Error "Purga de cache Cloudflare falhou: $($resp | ConvertTo-Json -Depth 5)"
        exit 1
    }
    Write-Host "==> Cache Cloudflare purgado com sucesso." -ForegroundColor Green
}
