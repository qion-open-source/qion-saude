import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from app.services import auditoria, leitura_csv
from app.services.html_seguro import limpar_html_rico

_RE_HTML = re.compile(r"<[^>]+>")
_RE_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_RE_FORMULA = re.compile(r"^[=+\-@\t\r]+")
# Conteúdo HTML vindo de outro sistema pode chegar com uma aspa simples antes e depois, o que quebra a exibição.
RE_HTML_ENTRE_ASPAS = re.compile(r"\s*'(<.*>)'\s*", re.DOTALL)
AVISO_HTML_ENTRE_ASPAS = "Conteúdo HTML entre aspas simples — aspas removidas"


@dataclass
class LinhaErro:
    numero: int
    campo: str
    motivo: str


@dataclass
class ResultadoImportacao:
    ok: bool
    inseridos: int = 0
    atualizados: int = 0
    erros: list[LinhaErro] = field(default_factory=list)
    motivo: str = ""


@dataclass
class CampoDescritor:
    perfil: str
    obrigatorio: bool
    max_len: int
    validador: Callable[[str], str | None] | None = None


@dataclass
class DescritorImportacao:
    tabela: str
    cabecalho: list[str]
    campos: dict[str, CampoDescritor]
    chave_natural: tuple[str, ...]
    rotulo_chave: str
    buscar_existentes: Callable[[list[tuple[str, ...]], sqlite3.Connection], dict[tuple[str, ...], dict]]
    upsert: Callable[[dict[str, str], sqlite3.Connection], None]
    max_bytes: int = 2 * 1024 * 1024
    # Hook opcional para regras cruzadas entre campos (ex.: padrao obrigatório
    # conforme o tipo). Recebe os valores já sanitizados da linha e devolve
    # (valores possivelmente normalizados, erro (campo, motivo) | None).
    normalizar_linha: Callable[[dict[str, str]], tuple[dict[str, str], tuple[str, str] | None]] | None = None
    # Hook opcional para validação que depende do banco (ex.: FK textual —
    # nome de categoria resolvido para id). Roda após normalizar_linha, pode
    # enriquecer `valores` (ex.: gravar um id resolvido) e devolve erro
    # (campo, motivo) | None. Diferente de normalizar_linha, recebe `conn`.
    validar_linha: Callable[[dict[str, str], sqlite3.Connection], tuple[str, str] | None] | None = None


@dataclass
class _LinhaValida:
    valores: dict[str, str]
    numero: int


@dataclass
class _Analise:
    linhas_validas: list[_LinhaValida]
    erros: list[LinhaErro]
    avisos: list[dict]
    erro_estrutural: str | None = None


def _sanitizar_texto_simples(valor: str) -> str:
    valor = valor.strip()
    valor = _RE_HTML.sub("", valor)
    valor = _RE_CTRL.sub("", valor)
    valor = _RE_FORMULA.sub("", valor).strip()
    return valor


def sanitizar_html_confiavel(valor: str) -> str:
    return limpar_html_rico(_RE_CTRL.sub("", valor)).strip()


def tirar_aspas_do_html(valor: str) -> tuple[str, bool]:
    entre_aspas = RE_HTML_ENTRE_ASPAS.fullmatch(valor)
    if entre_aspas:
        return entre_aspas.group(1), True
    return valor, False


def _sanitizar(valor: str, perfil: str) -> str:
    if perfil == "html_confiavel":
        return sanitizar_html_confiavel(valor)
    return _sanitizar_texto_simples(valor)


def _chave(descritor: DescritorImportacao, valores: dict[str, str]) -> tuple[str, ...]:
    return tuple(valores[campo] for campo in descritor.chave_natural)


def _analisar(descritor: DescritorImportacao, conteudo: bytes, conn: sqlite3.Connection | None = None) -> _Analise:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            conteudo.decode("latin-1")
            return _Analise(
                [],
                [],
                [],
                erro_estrutural=(
                    "O arquivo parece estar em Latin-1/Windows-1252 (padrão do Excel). "
                    "Salve novamente como CSV UTF-8 no Excel: Arquivo → Salvar como → "
                    "CSV UTF-8 (delimitado por ponto e vírgula)."
                ),
            )
        except UnicodeDecodeError:
            return _Analise([], [], [], erro_estrutural="O arquivo não está em UTF-8.")

    try:
        linhas = leitura_csv.ler_registros(texto)
    except leitura_csv.ErroLeituraCsv as e:
        return _Analise([], [], [], erro_estrutural=f"Linha {e.numero}: {e.motivo}.")
    if not linhas:
        return _Analise([], [], [], erro_estrutural="O arquivo está vazio.")

    cabecalho = [c.strip() for c in linhas[0]]
    if cabecalho != descritor.cabecalho:
        return _Analise(
            [],
            [],
            [],
            erro_estrutural=f"Cabeçalho inválido. Esperado: '{';'.join(descritor.cabecalho)}'.",
        )

    erros: list[LinhaErro] = []
    avisos: list[dict] = []
    validas: list[_LinhaValida] = []
    chaves_vistas: dict[tuple[str, ...], int] = {}

    for i, linha in enumerate(linhas[1:], start=2):
        if not linha or all(not c.strip() for c in linha):
            continue

        if len(linha) != len(descritor.cabecalho):
            erros.append(
                LinhaErro(
                    i,
                    "estrutura",
                    f"{len(linha)} coluna(s) encontrada(s), {len(descritor.cabecalho)} esperada(s) "
                    f"(verifique se algum campo contém ';' fora de aspas)",
                )
            )
            continue

        valores: dict[str, str] = {}
        linha_valida = True
        for campo_nome, valor_bruto in zip(descritor.cabecalho, linha, strict=True):
            campo_desc = descritor.campos[campo_nome]
            if campo_desc.perfil == "html_confiavel":
                valor_bruto, tinha_aspas = tirar_aspas_do_html(valor_bruto)
                if tinha_aspas:
                    avisos.append({"numero": i, "motivo": AVISO_HTML_ENTRE_ASPAS})
            valor = _sanitizar(valor_bruto, campo_desc.perfil)

            if campo_desc.obrigatorio and not valor:
                erros.append(LinhaErro(i, campo_nome, "Campo obrigatório ausente"))
                linha_valida = False
                break
            if campo_desc.max_len and len(valor) > campo_desc.max_len:
                erros.append(
                    LinhaErro(
                        i,
                        campo_nome,
                        f"Limite de {campo_desc.max_len} caracteres ultrapassado ({len(valor)} chars)",
                    )
                )
                linha_valida = False
                break
            if campo_desc.validador:
                motivo = campo_desc.validador(valor)
                if motivo:
                    erros.append(LinhaErro(i, campo_nome, motivo))
                    linha_valida = False
                    break

            valores[campo_nome] = valor

        if not linha_valida:
            continue

        if descritor.normalizar_linha:
            valores, erro_linha = descritor.normalizar_linha(valores)
            if erro_linha:
                campo_err, motivo_err = erro_linha
                erros.append(LinhaErro(i, campo_err, motivo_err))
                continue

        if descritor.validar_linha:
            erro_linha = descritor.validar_linha(valores, conn)
            if erro_linha:
                campo_err, motivo_err = erro_linha
                erros.append(LinhaErro(i, campo_err, motivo_err))
                continue

        chave = _chave(descritor, valores)
        if chave in chaves_vistas:
            avisos.append(
                {
                    "numero": i,
                    "motivo": (
                        f"{descritor.rotulo_chave} '{'/'.join(chave)}' duplicado no arquivo — "
                        f"linha {chaves_vistas[chave]} substituída por esta"
                    ),
                }
            )
            validas = [v for v in validas if _chave(descritor, v.valores) != chave]

        chaves_vistas[chave] = i
        validas.append(_LinhaValida(valores, i))

    return _Analise(validas, erros, avisos)


def validar_arquivo(descritor: DescritorImportacao, nome: str, tamanho: int) -> str | None:
    if not nome.lower().endswith(".csv"):
        return "Extensão inválida. Somente arquivos .csv são aceitos."
    if tamanho > descritor.max_bytes:
        limite_mb = descritor.max_bytes / (1024 * 1024)
        return f"Arquivo muito grande ({tamanho // 1024} KB). Limite: {limite_mb:g} MB."
    return None


def analisar_para_preview(descritor: DescritorImportacao, conteudo: bytes, conn: sqlite3.Connection) -> dict:
    analise = _analisar(descritor, conteudo, conn)
    if analise.erro_estrutural:
        return {"erro_arquivo": analise.erro_estrutural}

    chaves = [_chave(descritor, lv.valores) for lv in analise.linhas_validas]
    existentes = descritor.buscar_existentes(chaves, conn)

    erros_finais = list(analise.erros)
    novos = 0
    atualizados = 0
    total_validas = 0

    for lv in analise.linhas_validas:
        chave = _chave(descritor, lv.valores)
        dado = existentes.get(chave)
        if dado and dado.get("bloqueado_mensagem"):
            erros_finais.append(LinhaErro(lv.numero, descritor.chave_natural[0], dado["bloqueado_mensagem"]))
            continue
        if dado and dado.get("ativo") == 0:
            erros_finais.append(
                LinhaErro(
                    lv.numero,
                    descritor.chave_natural[0],
                    f"{descritor.rotulo_chave} '{'/'.join(chave)}' existe mas está inativo — "
                    f"reative-o manualmente antes de importar",
                )
            )
            continue
        total_validas += 1
        if dado:
            atualizados += 1
        else:
            novos += 1

    return {
        "novos": novos,
        "atualizados": atualizados,
        "erros": erros_finais,
        "avisos": analise.avisos,
        "total_validas": total_validas,
    }


def executar(
    descritor: DescritorImportacao, conteudo: bytes, conn: sqlite3.Connection, usuario_id: int | None = None
) -> ResultadoImportacao:
    analise = _analisar(descritor, conteudo, conn)
    if analise.erro_estrutural:
        return ResultadoImportacao(ok=False, motivo=analise.erro_estrutural)

    conn.execute("BEGIN IMMEDIATE")
    try:
        chaves = [_chave(descritor, lv.valores) for lv in analise.linhas_validas]
        existentes = descritor.buscar_existentes(chaves, conn)

        erros_finais = list(analise.erros)
        novos = 0
        atualizados = 0
        processadas: list[tuple[tuple[str, ...], dict | None]] = []

        for lv in analise.linhas_validas:
            chave = _chave(descritor, lv.valores)
            dado = existentes.get(chave)
            if dado and dado.get("bloqueado_mensagem"):
                erros_finais.append(LinhaErro(lv.numero, descritor.chave_natural[0], dado["bloqueado_mensagem"]))
                continue
            if dado and dado.get("ativo") == 0:
                erros_finais.append(
                    LinhaErro(
                        lv.numero,
                        descritor.chave_natural[0],
                        f"{descritor.rotulo_chave} '{'/'.join(chave)}' existe mas está inativo(a) — "
                        f"reative-o manualmente antes de importar",
                    )
                )
                continue
            if descritor.validar_linha:
                # Item 1.16: a regra da linha leu o banco antes da transação; outro pedido pode tê-lo mudado.
                erro_linha = descritor.validar_linha(lv.valores, conn)
                if erro_linha:
                    erros_finais.append(LinhaErro(lv.numero, *erro_linha))
                    continue
            descritor.upsert(lv.valores, conn)
            processadas.append((chave, dado))
            if dado:
                atualizados += 1
            else:
                novos += 1

        if processadas:
            pos_estado = descritor.buscar_existentes([c for c, _ in processadas], conn)
            for chave, dado_antes in processadas:
                pos = pos_estado.get(chave)
                if pos and pos.get("id"):
                    auditoria.registrar(
                        conn,
                        usuario_id,
                        "CREATE" if not dado_antes else "UPDATE",
                        descritor.tabela,
                        pos["id"],
                        antes=dado_antes,
                        depois=pos,
                        origem="importacao",
                    )

        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return ResultadoImportacao(
            ok=False,
            motivo=f"Conflito de integridade ao gravar {descritor.rotulo_chave} — revise o arquivo e tente novamente.",
        )
    except Exception:
        conn.rollback()
        raise

    return ResultadoImportacao(
        ok=True,
        inseridos=novos,
        atualizados=atualizados,
        erros=erros_finais,
    )
