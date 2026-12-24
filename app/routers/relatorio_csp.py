import json

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app import csp

router = APIRouter()

_LIMITE_CORPO = 16_384


def _sem_conteudo() -> Response:
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post(csp.CAMINHO_RELATORIO, include_in_schema=False)
async def receber_relatorio_csp(request: Request):
    corpo = b""
    async for pedaco in request.stream():
        corpo += pedaco
        if len(corpo) > _LIMITE_CORPO:
            return _sem_conteudo()
    try:
        dados = json.loads(corpo)
    except ValueError:
        dados = None
    csp.registrar(dados)
    return _sem_conteudo()
