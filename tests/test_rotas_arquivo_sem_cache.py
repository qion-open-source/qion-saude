import ast
from pathlib import Path

_ROUTERS = Path(__file__).resolve().parent.parent / "app" / "routers"
_CLASSES_DE_ARQUIVO = {"FileResponse", "Response"}


def _respostas_de_arquivo_sem_cache_control() -> list[str]:
    faltando = []
    for caminho in sorted(_ROUTERS.glob("*.py")):
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)):
                continue
            headers = next((k.value for k in no.keywords if k.arg == "headers"), None)
            chaves = (
                [c.value for c in headers.keys if isinstance(c, ast.Constant)] if isinstance(headers, ast.Dict) else []
            )
            if no.func.id not in _CLASSES_DE_ARQUIVO and "Content-Disposition" not in chaves:
                continue
            if "Cache-Control" not in chaves:
                faltando.append(f"{caminho.name}:{no.lineno}")
    return faltando


# Itens 24.112 e 24.113: toda resposta de arquivo (FileResponse, Response montada à mão ou qualquer resposta com
# Content-Disposition) diz ao navegador se pode guardar; arquivo clínico sai com "private, no-store".
def test_toda_resposta_de_arquivo_declara_cache_control():
    assert _respostas_de_arquivo_sem_cache_control() == []
