import sqlite3

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.corpo_limitado import TETO_CORPO_WEBHOOK, ler_corpo_com_teto
from app.dependencies import get_db
from app.erros import ErroTela
from app.repositories import pagamentos as repo_pag
from app.services import pagamentos_webhook as svc_webhook
from app.services.pagamentos_cadastro import ASAAS_WEBHOOK_PREFIXO

router = APIRouter()

# Resposta idêntica para "token não encontrado" e "checkout sem link gerado":
# não diferencia os dois casos (evita enumeração de tokens entre clínicas —
# mesmo princípio de app/routers/documentos.py, DG7).
_NAO_ENCONTRADO = "Link de pagamento não encontrado."


@router.get("/pagamentos/r/{token}")
def redirecionar_pagamento(token: str, conn: sqlite3.Connection = Depends(get_db)):
    transacao = repo_pag.buscar_transacao_por_gateway_link_token(token, conn)
    if not transacao or not transacao["gateway_link_pagamento"]:
        raise ErroTela(_NAO_ENCONTRADO, 404)
    return RedirectResponse(url=transacao["gateway_link_pagamento"], status_code=307)


@router.post(ASAAS_WEBHOOK_PREFIXO + "/{webhook_id_publico}")
async def webhook_asaas(webhook_id_publico: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    body = await ler_corpo_com_teto(request, TETO_CORPO_WEBHOOK)
    if body is None:
        return JSONResponse(  # noqa: BR13 -- resposta ao provedor de pagamento, não à tela
            {"status": "erro", "erro": "corpo_grande_demais"}, status_code=413
        )
    token = request.headers.get("asaas-access-token", "")
    resultado = await svc_webhook.handle_webhook_asaas(webhook_id_publico, body, token, conn)
    if not resultado.get("ok"):
        return JSONResponse(  # noqa: BR13 -- resposta ao provedor de pagamento, não à tela
            {"status": "erro", "erro": resultado.get("erro")},
            status_code=resultado.get("status", 400),
        )
    return JSONResponse({"status": "ok"})
