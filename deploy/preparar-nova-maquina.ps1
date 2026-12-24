<#
.SYNOPSIS
    QiON — checagem e automacao das partes reproduziveis da migracao de maquina de dev.
.DESCRIPTION
    Cobre as 3 partes que podem ser automatizadas na migracao para uma maquina nova:
      1) Instalar as extensoes do VS Code usadas neste projeto.
      2) Checar se as variaveis de ambiente/arquivos necessarios estao presentes
         (nao le nem imprime valores de segredo, so confirma presenca).
      3) Testar se a chave SSH de deploy (qion_deploy) acessa a droplet.
    Logins interativos (Claude Code, GitHub via Git Credential Manager, token da
    DigitalOcean via 'doctl auth init', token do Cloudflare) continuam manuais —
    este script so verifica o estado, nunca autentica por voce.
.EXAMPLE
    .\deploy\preparar-nova-maquina.ps1 -VpsIp 203.0.113.10
    .\deploy\preparar-nova-maquina.ps1 -PularSsh
#>

param(
    [string]$ProjectRoot,
    [string]$VpsIp,
    [string]$SshKey = "$env:USERPROFILE\.ssh\qion_deploy",
    [switch]$PularExtensoes,
    [switch]$PularSsh
)

$ErrorActionPreference = "Stop"

# Sem -ProjectRoot, usa o repositorio em que este script esta.
if (-not $ProjectRoot) { $ProjectRoot = Split-Path -Parent $PSScriptRoot }

function Write-Secao([string]$Titulo) {
    Write-Host ""
    Write-Host "== $Titulo ==" -ForegroundColor Cyan
}

function Write-Ok([string]$Msg)   { Write-Host "  [OK] $Msg" -ForegroundColor Green }
function Write-Falta([string]$Msg) { Write-Host "  [FALTA] $Msg" -ForegroundColor Yellow }
function Write-Erro([string]$Msg)  { Write-Host "  [ERRO] $Msg" -ForegroundColor Red }

if (-not $PularSsh -and [string]::IsNullOrWhiteSpace($VpsIp)) {
    Write-Erro "-VpsIp e obrigatorio sem -PularSsh (IP da droplet: painel da DigitalOcean ou deploy/listar_clientes_provedores.py)."
    exit 2
}

# ─── 1. Extensoes do VS Code ─────────────────────────────────────────────────
if (-not $PularExtensoes) {
    Write-Secao "Extensoes do VS Code"

    if (-not (Get-Command code -ErrorAction SilentlyContinue)) {
        Write-Erro "comando 'code' nao encontrado no PATH. Abra o VS Code uma vez ou adicione ao PATH e rode de novo."
    } else {
        $extensoesAlvo = @(
            "ms-python.python",
            "ms-python.vscode-pylance",
            "ms-python.debugpy",
            "ms-python.vscode-python-envs",
            "anthropic.claude-code",
            "mtxr.sqltools",
            "mtxr.sqltools-driver-sqlite",
            "rangav.vscode-thunder-client",
            "bierner.markdown-mermaid",
            "redhat.vscode-yaml",
            "mechatroner.rainbow-csv",
            "tomoki1207.pdf",
            "ms-edgedevtools.vscode-edge-devtools",
            "ms-vscode.powershell",
            "ms-azuretools.vscode-containers",
            "ms-vscode-remote.remote-wsl",
            "ms-vscode-remote.remote-containers",
            "ms-kubernetes-tools.vscode-kubernetes-tools",
            "github.codespaces"
        )

        $instaladas = @(code --list-extensions)

        foreach ($ext in $extensoesAlvo) {
            if ($instaladas -contains $ext) {
                Write-Ok $ext
            } else {
                Write-Host "  instalando $ext ..." -ForegroundColor DarkGray
                code --install-extension $ext --force | Out-Null
                if ($LASTEXITCODE -eq 0) {
                    Write-Ok "$ext (instalada agora)"
                } else {
                    Write-Erro "$ext (falhou, exit code $LASTEXITCODE)"
                }
            }
        }
    }
}

# ─── 2. Variaveis de ambiente e arquivos necessarios ─────────────────────────
Write-Secao "Variaveis de ambiente e arquivos"

$envPath = Join-Path $ProjectRoot ".env"
$envExamplePath = Join-Path $ProjectRoot ".env.example"

if (-not (Test-Path $envPath)) {
    Write-Falta "$envPath nao existe. Copie o .env da maquina antiga (fora do git, por canal seguro)."
} else {
    Write-Ok "$envPath presente."
    if (Test-Path $envExamplePath) {
        $chavesEsperadas = (Select-String -Path $envExamplePath -Pattern '^[A-Z0-9_]+=').Line |
            ForEach-Object { ($_ -split '=')[0] } | Sort-Object -Unique
        $chavesPresentes = (Select-String -Path $envPath -Pattern '^[A-Z0-9_]+=').Line |
            ForEach-Object { ($_ -split '=')[0] } | Sort-Object -Unique
        $faltando = $chavesEsperadas | Where-Object { $_ -notin $chavesPresentes }
        if ($faltando) {
            Write-Falta "chaves ausentes em .env (comparado a .env.example): $($faltando -join ', ')"
        } else {
            Write-Ok "todas as chaves de .env.example estao presentes em .env (valores nao verificados)."
        }
    }
}

if ($env:CF_API_TOKEN) {
    Write-Ok "CF_API_TOKEN definido nesta sessao."
} else {
    Write-Falta "CF_API_TOKEN nao definido. Necessario para 'deploy/provisionar_cliente.py' (Cloudflare)."
    Write-Host "    defina com: `$env:CF_API_TOKEN = '...'" -ForegroundColor DarkGray
}

$doctlConfig = Join-Path $env:APPDATA "doctl\config.yaml"
if (Test-Path $doctlConfig) {
    Write-Ok "doctl ja tem config em $doctlConfig (rode 'doctl account get' para confirmar que o token e valido)."
} else {
    Write-Falta "doctl sem config. Rode 'doctl auth init' com um token novo da DigitalOcean."
}

if (Get-Command git -ErrorAction SilentlyContinue) {
    $credHelper = git config --system --get credential.helper 2>$null
    if ($credHelper) {
        Write-Ok "Git Credential Manager configurado (credential.helper=$credHelper). Login do GitHub acontece no primeiro push/pull."
    } else {
        Write-Falta "credential.helper nao configurado a nivel de sistema. Reinstale o Git for Windows (ele configura isso sozinho)."
    }
} else {
    Write-Erro "git nao encontrado no PATH."
}

# ─── 3. Teste da chave SSH de deploy ──────────────────────────────────────────
if (-not $PularSsh) {
    Write-Secao "Chave SSH de deploy (qion_deploy)"

    if (-not (Test-Path $SshKey)) {
        Write-Falta "$SshKey nao encontrada. Copie o par de chaves da maquina antiga (~/.ssh/qion_deploy + .pub)."
    } else {
        Write-Ok "$SshKey presente."
        Write-Host "  testando acesso a root@${VpsIp} ..." -ForegroundColor DarkGray
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $resultado = ssh -i $SshKey -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new `
            root@$VpsIp "echo QION_SSH_OK" 2>&1
        $ErrorActionPreference = $prevEap
        if ($resultado -match "QION_SSH_OK") {
            Write-Ok "conexao SSH com a droplet ($VpsIp) funcionando."
        } else {
            Write-Erro "falha ao conectar em root@${VpsIp}: $resultado"
        }
    }
}

# ─── Resumo — o que continua manual ──────────────────────────────────────────
Write-Secao "Pendente (login manual, nao automatizavel)"
Write-Host "  - Claude Code: rodar 'claude' e logar com a conta Anthropic." -ForegroundColor Yellow
Write-Host "  - Claude Cowork: logar em claude.ai com a mesma conta." -ForegroundColor Yellow
Write-Host "  - GitHub: primeiro 'git push'/'git pull' abre o navegador (Git Credential Manager)." -ForegroundColor Yellow
Write-Host "  - DigitalOcean: 'doctl auth init' com um token novo, se ainda nao configurado." -ForegroundColor Yellow
Write-Host "  - Cloudflare: token em CF_API_TOKEN precisa ser colado manualmente na sessao." -ForegroundColor Yellow
