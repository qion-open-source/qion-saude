from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from app.dependencies import get_current_user
from app.services import editor_imagens as svc

router = APIRouter()


@router.post("/imagens/{contexto}")
async def upload_imagem(
    contexto: str,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
):
    if contexto not in svc.CONTEXTOS_VALIDOS:
        raise HTTPException(status_code=404, detail="Contexto desconhecido")
    conteudo = await arquivo.read()
    mime = arquivo.content_type or ""
    try:
        nome_arquivo = await run_in_threadpool(svc.processar_upload, contexto, conteudo, mime)
    except svc.ArquivoMuitoGrande as e:
        raise HTTPException(status_code=413, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return JSONResponse(
        status_code=201,
        content={"url": f"/api/editor/imagens/{contexto}/{nome_arquivo}"},
    )


@router.get("/imagens/{contexto}/{arquivo}")
def baixar_imagem(
    contexto: str,
    arquivo: str,
    usuario_id: int = Depends(get_current_user),
):
    caminho = svc.resolver_caminho(contexto, arquivo)
    if not caminho:
        raise HTTPException(status_code=404, detail="Imagem não encontrada")
    return FileResponse(
        path=caminho,
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store"},
    )
