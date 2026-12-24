import sqlite3

from app.services.implantacao import criacao_profissionais as criacao
from app.services.implantacao import parser
from app.services.importacao_lote import LinhaErro, ResultadoImportacao

COLUNAS = criacao.CABECALHO
_NOME_ARQUIVO = "Arquivo"
_MAX_BYTES = 2 * 1024 * 1024
_SEM_PROFISSIONAIS = "O arquivo não tem nenhum profissional."
_AVISO_PESSOA_CADASTRADA = "CPF de uma pessoa já cadastrada sem usuário: o usuário será ligado a essa pessoa"


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    if not nome.lower().endswith(".csv"):
        return "Extensão inválida. Somente arquivos .csv são aceitos."
    if tamanho > _MAX_BYTES:
        return f"Arquivo muito grande ({tamanho // 1024} KB). Limite: 2 MB."
    return None


def _separar(conteudo: bytes, conn: sqlite3.Connection) -> tuple[list[criacao.Linha], list[LinhaErro]]:
    linhas, erros = criacao.ler_conteudo(_NOME_ARQUIVO, conteudo)
    erros += criacao.conferir_no_banco(linhas, conn)
    com_erro = {erro.numero for erro in erros}
    validas = [linha for linha in linhas if linha.numero not in com_erro]
    return validas, sorted(erros, key=lambda erro: erro.numero)


def _existentes(linhas: list[criacao.Linha]) -> int:
    return sum(1 for linha in linhas if linha.situacao == criacao.EXISTENTE)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    try:
        validas, erros = _separar(conteudo, conn)
    except parser.ErroArquivoPacote as e:
        return {"erro_arquivo": str(e)}
    if not validas and not erros:
        return {"erro_arquivo": _SEM_PROFISSIONAIS}
    existentes = _existentes(validas)
    avisos = [
        {"numero": linha.numero, "motivo": _AVISO_PESSOA_CADASTRADA} for linha in validas if linha.pessoa_id is not None
    ]
    return {
        "novos": len(validas) - existentes,
        "atualizados": existentes,
        "erros": erros,
        "avisos": avisos,
        "total_validas": len(validas),
    }


def executar(conteudo: bytes, conn: sqlite3.Connection, usuario_id: int) -> ResultadoImportacao:
    try:
        validas, erros = _separar(conteudo, conn)
    except parser.ErroArquivoPacote as e:
        return ResultadoImportacao(ok=False, motivo=str(e))
    if not validas and not erros:
        return ResultadoImportacao(ok=False, motivo=_SEM_PROFISSIONAIS)
    existentes = _existentes(validas)
    try:
        criacao.executar(validas, conn, ator_id=usuario_id, origem="importacao")
    except ValueError as e:
        return ResultadoImportacao(ok=False, motivo=str(e))
    return ResultadoImportacao(ok=True, inseridos=len(validas) - existentes, atualizados=existentes, erros=erros)
