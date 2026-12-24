import sqlite3
from collections.abc import Callable


def buscar_modelos_json(
    q: str,
    conn: sqlite3.Connection,
    buscar_por_texto: Callable[[str, sqlite3.Connection], list],
) -> list[dict]:
    # Payload de autocomplete de modelos (id/titulo/descricao) -- forma idêntica
    # nos handlers GET /modelos/buscar de documentos e prontuarios (CR14). A
    # função de repositório varia por domínio e entra como Callable.
    termo = q.strip()
    if len(termo) < 2:
        return []
    return [
        {"id": str(m["id"]), "titulo": m["titulo"], "descricao": m["descricao"] or ""}
        for m in buscar_por_texto(termo, conn)
    ]
