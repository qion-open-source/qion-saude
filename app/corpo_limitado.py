from starlette.requests import Request

# Item 25.5: os avisos da Meta e do Asaas têm poucos KB; 1 MiB deixa folga.
TETO_CORPO_WEBHOOK = 1_048_576


async def ler_corpo_com_teto(request: Request, teto: int) -> bytes | None:
    """Devolve None quando o corpo passa do teto. Para rota pública: quem ainda não provou quem é não faz o servidor
    guardar na memória um corpo grande (o nginx aceita até 110 MB para os anexos)."""
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > teto:
        return None
    corpo = bytearray()
    async for pedaco in request.stream():
        corpo += pedaco
        if len(corpo) > teto:
            return None
    return bytes(corpo)
