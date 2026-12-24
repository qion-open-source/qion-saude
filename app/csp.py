import logging
import re
import secrets
from urllib.parse import urlsplit

_LOG = logging.getLogger("app.csp")

# Item 24.120: a política vale nas telas; o /static/ do nginx segue só de relatório (§9.1 do runbook de monitoramento)
CABECALHO = "Content-Security-Policy"
CAMINHO_RELATORIO = "/csp-relatorio"
POLITICA = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        # Item 24.120: estilo escrito no HTML fica liberado (fichas, FullCalendar, Quill); código não
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self' https://viacep.com.br",
        "media-src 'self' blob:",
        "frame-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
        f"report-uri {CAMINHO_RELATORIO}",
    )
)


_TRECHO_DO_SCRIPT = "script-src 'self';"


# Item 24.120: a Cloudflare lê o nonce do cabeçalho e o põe no script que injeta (JavaScript Detections);
# as telas do QiON não usam o nonce, e o /static/ do nginx sai com a POLITICA sem ele.
# Sem o trecho, a troca não acharia lugar e o script da Cloudflare seria bloqueado sem aviso nenhum.
def politica_com_nonce(nonce: str) -> str:
    if _TRECHO_DO_SCRIPT not in POLITICA:
        raise RuntimeError("POLITICA sem o trecho script-src 'self'; o nonce não tem onde entrar")
    return POLITICA.replace(_TRECHO_DO_SCRIPT, f"script-src 'self' 'nonce-{nonce}';", 1)


def novo_nonce() -> str:
    return secrets.token_urlsafe(18)


_LIMITE_TEXTO = 200
_LIMITE_VISTOS = 1000
# Item 24.10: um aviso por violação distinta em cada processo, para o journal não encher.
# Item 24.120: o modo entra na chave, senão o aviso de uma aba antiga esconde o bloqueio igual que chega depois
_vistos: set[tuple[str, str, str, str]] = set()


def _texto(valor) -> str:
    return str(valor or "")[:_LIMITE_TEXTO]


def _caminho(valor) -> str:
    texto = str(valor or "")
    if "://" not in texto:
        return _texto(texto)
    caminho = urlsplit(texto).path or "/"
    return _texto(re.sub(r"/[^/]*\d[^/]*", "/:n", caminho))


def _origem(valor) -> str:
    texto = str(valor or "")
    if "://" not in texto:
        return _texto(texto)
    partes = urlsplit(texto)
    return _texto(f"{partes.scheme}://{partes.netloc}")


def resumir(dados) -> dict | None:
    relatorio = dados.get("csp-report") if isinstance(dados, dict) else None
    if not isinstance(relatorio, dict):
        return None
    linha = relatorio.get("line-number")
    return {
        # Item 24.120: "enforce" quando a política valia e bloqueou; o /static/ do nginx manda "report"
        "modo": _texto(relatorio.get("disposition")),
        "diretiva": _texto(relatorio.get("effective-directive") or relatorio.get("violated-directive")),
        "bloqueado": _origem(relatorio.get("blocked-uri")),
        "pagina": _caminho(relatorio.get("document-uri")),
        "arquivo": _caminho(relatorio.get("source-file")),
        "linha": linha if isinstance(linha, int) else 0,
    }


def registrar(dados) -> bool:
    resumo = resumir(dados)
    if resumo is None:
        return False
    chave = (resumo["modo"], resumo["diretiva"], resumo["bloqueado"], resumo["pagina"])
    if chave in _vistos or len(_vistos) >= _LIMITE_VISTOS:
        return False
    _vistos.add(chave)
    _LOG.warning(
        "CSP (aviso): modo=%s diretiva=%s bloqueado=%s pagina=%s arquivo=%s linha=%s",
        resumo["modo"],
        resumo["diretiva"],
        resumo["bloqueado"],
        resumo["pagina"],
        resumo["arquivo"],
        resumo["linha"],
    )
    return True
