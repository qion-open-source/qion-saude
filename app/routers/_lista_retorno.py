from urllib.parse import quote

from app.utils import resolver_page_size


def qs_retorno_categorias(ret_page: int, ret_q: str, ret_page_size: int | None) -> str:
    """Querystring de retorno (page/page_size/q) para listas de categoria --
    compartilhada entre os routers financeiro e pops (A3)."""
    partes = [f"page={ret_page or 1}", f"page_size={resolver_page_size(ret_page_size)}"]
    if ret_q:
        partes.append(f"q={quote(ret_q)}")
    return "&".join(partes)


def url_lista_modelo(base: str, ret_page: int, ret_page_size: int | None, anchor: str, **filtros: str) -> str:
    if not ret_page:
        return f"{base}?ok=1&_anchor={anchor}"
    partes = [f"page={ret_page}", f"page_size={resolver_page_size(ret_page_size)}"]
    partes += [f"{nome}={quote(str(valor))}" for nome, valor in filtros.items() if valor]
    return f"{base}?ok=1&{'&'.join(partes)}&_anchor={anchor}"


def qs_reabrir_formulario(ret_page: int, ret_page_size: int | None, **filtros: str) -> str:
    if not ret_page:
        return ""
    partes = [f"ret_page={ret_page}", f"ret_page_size={ret_page_size or 0}"]
    partes += [f"ret_{nome}={quote(str(valor))}" for nome, valor in filtros.items() if valor]
    return "&" + "&".join(partes)
