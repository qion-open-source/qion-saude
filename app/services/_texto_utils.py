import re


def normalizar_conteudo(html: str) -> str:
    html = html.strip()
    html = re.sub(r"(<p[^>]*><br\s*/?></p>\s*)+$", "", html).strip()
    return html


def conteudo_tem_texto(html: str) -> bool:
    return bool(re.sub(r"<[^>]+>", "", html).strip())
