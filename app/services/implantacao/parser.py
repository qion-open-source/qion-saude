from collections.abc import Iterator
from pathlib import Path

from app.services import leitura_csv


class ErroArquivoPacote(ValueError):
    """Falha estrutural do arquivo (camada 1 de validação — §4.6): impede a
    leitura da entidade inteira, não é reportada como ocorrência por linha."""


_MAX_LINHAS_LISTADAS = 20


def _linha_vazia(linha: list[str]) -> bool:
    return not linha or all(not c.strip() for c in linha)


def _mensagem_colunas(nome: str, divergentes: list[tuple[int, int]], esperadas: int) -> str:
    listadas = ", ".join(f"{numero} ({colunas})" for numero, colunas in divergentes[:_MAX_LINHAS_LISTADAS])
    restantes = len(divergentes) - _MAX_LINHAS_LISTADAS
    if restantes > 0:
        listadas += f" e mais {restantes}"
    return (
        f"{nome}: {len(divergentes)} linha(s) com número de colunas diferente de {esperadas}: {listadas}. "
        "Campo com ';' (inclusive entidades HTML como &nbsp;) precisa estar entre aspas."
    )


def ler_csv(caminho: Path, cabecalho_esperado: list[str]) -> Iterator[tuple[int, dict[str, str]]]:
    if not caminho.is_file():
        raise ErroArquivoPacote(f"{caminho.name}: arquivo não encontrado no pacote.")
    yield from ler_csv_conteudo(caminho.name, caminho.read_bytes(), cabecalho_esperado)


def ler_csv_conteudo(nome: str, conteudo: bytes, cabecalho_esperado: list[str]) -> Iterator[tuple[int, dict[str, str]]]:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ErroArquivoPacote(
            f"{nome}: arquivo não está em UTF-8. Salve novamente como CSV UTF-8 (delimitado por ponto e vírgula)."
        ) from e

    try:
        linhas = leitura_csv.ler_registros(texto)
    except leitura_csv.ErroLeituraCsv as e:
        raise ErroArquivoPacote(f"{nome}:{e.numero}: {e.motivo}.") from e
    if not linhas:
        raise ErroArquivoPacote(f"{nome}: arquivo vazio.")

    cabecalho = [c.strip() for c in linhas[0]]
    if cabecalho != cabecalho_esperado:
        raise ErroArquivoPacote(f"{nome}: cabeçalho inválido. Esperado: '{';'.join(cabecalho_esperado)}'.")

    divergentes = [
        (numero, len(linha))
        for numero, linha in enumerate(linhas[1:], start=2)
        if not _linha_vazia(linha) and len(linha) != len(cabecalho_esperado)
    ]
    if divergentes:
        raise ErroArquivoPacote(_mensagem_colunas(nome, divergentes, len(cabecalho_esperado)))

    for numero, linha in enumerate(linhas[1:], start=2):
        if _linha_vazia(linha):
            continue
        yield numero, dict(zip(cabecalho_esperado, linha, strict=True))
