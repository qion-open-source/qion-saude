import math
from datetime import UTC, date, datetime, timedelta, timezone
from urllib.parse import quote

from titlecase import titlecase as _titlecase

_MINUSCULAS_PT = frozenset({"de", "da", "do", "das", "dos", "e"})


def _titlecase_callback(word, **kwargs):
    if word.lower() in _MINUSCULAS_PT:
        return word.lower()
    return None


def nome_proprio(s: str) -> str:
    """Titlecase com preposições/conectivos pt-BR em minúsculo (de, da, do, das, dos, e)."""
    return _titlecase(s or "", callback=_titlecase_callback)


def eh_dono_ou_gestor(dono_usuario_id: int, usuario_id: int, papel: str) -> bool:
    """administrador/colaborador acessam qualquer registro; profissional só o próprio."""
    return papel != "profissional" or dono_usuario_id == usuario_id


def eh_dono_ou_administrador(dono_usuario_id: int, usuario_id: int, papel: str) -> bool:
    """Exceção restrita a administrador — colaborador NÃO se qualifica (ao contrário de eh_dono_ou_gestor)."""
    return dono_usuario_id == usuario_id or papel == "administrador"


def formatar_nome_curto(nome_completo: str) -> str:
    """Primeiro nome + último sobrenome: 'Claudia Valerio de Souza' -> 'Claudia Souza'."""
    partes = (nome_completo or "").strip().split()
    if not partes:
        return ""
    if len(partes) == 1:
        return partes[0]
    return f"{partes[0]} {partes[-1]}"


def agora() -> datetime:
    """Instante atual, naive no fuso local.

    Política datetime do sistema: comparações de negócio (conflitos, slots,
    janelas de transição) usam esta função — naive, fuso do SO.
    Payloads de assinatura criptográfica (hash SHA-256) usam
    datetime.now(timezone.utc) diretamente nos services, para rastreabilidade
    independente de fuso. Não misturar os dois domínios.
    """
    return datetime.now()


def sanitizar_periodo(data_inicio: str, data_fim: str) -> tuple[str, str, str]:
    """Valida data_inicio/data_fim como data ISO (date.fromisoformat). Valor
    malformado é descartado — tratado como se o filtro não tivesse sido enviado
    (mesmo comportamento do campo ausente), nunca 422 nem WHERE que não bate com
    nada (BR9). Retorna (inicio, fim, aviso): aviso vazio quando tudo válido, ou
    mensagem pronta para X-Toast-Warning nomeando o(s) campo(s) descartado(s)."""
    inicio = (data_inicio or "").strip()
    fim = (data_fim or "").strip()
    descartados: list[str] = []
    if inicio:
        try:
            date.fromisoformat(inicio)
        except ValueError:
            inicio = ""
            descartados.append("inicial")
    if fim:
        try:
            date.fromisoformat(fim)
        except ValueError:
            fim = ""
            descartados.append("final")
    if not descartados:
        aviso = ""
    elif len(descartados) == 2:
        aviso = "Datas inicial e final ignoradas: formato inválido."
    else:
        aviso = f"Data {descartados[0]} ignorada: formato inválido."
    return inicio, fim, aviso


def aplicar_toast(response, *, sucesso: str = "", aviso: str = "", erro: str = "") -> None:
    """Anexa headers X-Toast-Success/Warning/Error à resposta, percent-encoded via
    quote(). O listener de app/static/js/modules/htmx.js decodifica com
    decodeURIComponent. Encoding é obrigatório: Starlette serializa header como
    latin-1 e navegadores/clients decodificam header não-ASCII de forma
    inconsistente (mensagens em pt-BR têm acento) — sem encode o request 500."""
    if sucesso:
        response.headers["X-Toast-Success"] = quote(sucesso)
    if aviso:
        response.headers["X-Toast-Warning"] = quote(aviso)
    if erro:
        response.headers["X-Toast-Error"] = quote(erro)


def fmt_brl(value) -> str:
    """Formata número no padrão brasileiro: 1350.5 → '1.350,50'."""
    if value is None:
        return "0,00"
    inteiro, decimal = f"{float(value):.2f}".split(".")
    inteiro_fmt = f"{int(inteiro):,}".replace(",", ".")
    return f"{inteiro_fmt},{decimal}"


_VALOR_MAXIMO_BRL = 999_999_999.99


# Item 25.12: inf passa no CHECK do banco, e a soma e a formatação do valor derrubam as telas do financeiro.
def em_centavos(valor: float) -> float:
    if not math.isfinite(valor) or abs(valor) > _VALOR_MAXIMO_BRL:
        raise ValueError("Informe um valor em reais, de até R$ 999.999.999,99.")
    return round(valor, 2)


def parsear_brl(texto: str) -> float:
    """Converte valor em formato BR para float: '1.350,50' → 1350.5."""
    valor = float((texto or "0").strip().replace(".", "").replace(",", "."))
    # Item 25.25: o sinal vem antes do arredondamento; -0,001 viraria zero.
    if valor < 0:
        raise ValueError("O valor não pode ser negativo.")
    return em_centavos(valor)


QUANTIDADE_MAXIMA = 999


# Item 25.25: um número de 31 dígitos passa no int() e estoura o INTEGER do SQLite (OverflowError, erro 500).
def conferir_quantidade(quantidade: int) -> int:
    if not 1 <= quantidade <= QUANTIDADE_MAXIMA:
        raise ValueError(f"A quantidade vai de 1 a {QUANTIDADE_MAXIMA}.")
    return quantidade


def query_int_opcional(valor: str) -> int | None:
    """Converte query param opcional para int; "" / espaços / não-numérico → None."""
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        return int(valor)
    except ValueError:
        return None


PAGE_SIZE_OPCOES: tuple[int, ...] = (5, 10, 20, 40, 80, 160, 320)
PAGE_SIZE_PADRAO = 5


def resolver_page_size(valor: int | None, padrao: int = PAGE_SIZE_PADRAO) -> int:
    """Valida tamanho de página contra PAGE_SIZE_OPCOES; fora do conjunto (ou None) -> padrao."""
    if valor in PAGE_SIZE_OPCOES:
        return valor
    return padrao


def paginar(total: int, page: int, por_pagina: int = PAGE_SIZE_PADRAO, primeiro_registro: int | None = None) -> dict:
    total_paginas = max(1, (total + por_pagina - 1) // por_pagina)
    if primeiro_registro:
        offset = max(0, min(primeiro_registro - 1, max(0, total - 1)))
        pagina = min(offset // por_pagina + 1, total_paginas)
    else:
        pagina = max(1, min(page, total_paginas))
        offset = (pagina - 1) * por_pagina
    return {
        "pagina": pagina,
        "total_paginas": total_paginas,
        "total": total,
        "offset": offset,
        "por_pagina": por_pagina,
    }


def fmt_cnpj(cnpj):
    if not cnpj:
        return ""
    d = "".join(c for c in str(cnpj) if c.isdigit())
    if len(d) != 14:
        return cnpj
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def fmt_data(data):
    if not data:
        return ""
    try:
        from datetime import date as _date

        # Aceita tanto "YYYY-MM-DD" quanto "YYYY-MM-DDTHH:MM:SS"
        d = _date.fromisoformat(str(data)[:10])
        return f"{d.day:02d}/{d.month:02d}/{d.year}"
    except (ValueError, TypeError):
        return str(data)


def calcular_idade(data_nascimento) -> int | None:
    if not data_nascimento:
        return None
    try:
        from datetime import date as _date

        nascimento = _date.fromisoformat(str(data_nascimento)[:10])
    except (ValueError, TypeError):
        return None
    hoje = agora().date()
    idade = hoje.year - nascimento.year
    if (hoje.month, hoje.day) < (nascimento.month, nascimento.day):
        idade -= 1
    return idade if idade >= 0 else None


def fmt_dt(s: str) -> str:
    if not s:
        return "—"
    try:
        from datetime import datetime as _dt

        dt = _dt.fromisoformat(s)
        return dt.strftime("%d/%m/%Y %H:%M")
    except (ValueError, TypeError):
        return s


# Brasil aboliu o horário de verão em 2019; America/Sao_Paulo = UTC-3 fixo.
TZ_BRASIL = timezone(timedelta(hours=-3))
MODIFICADOR_SQLITE_BRASIL = f"{TZ_BRASIL.utcoffset(None) // timedelta(hours=1):+d} hours"


def utc_local(valor):
    texto = str(valor or "")
    if len(texto) <= 10:
        return valor
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        return valor
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(TZ_BRASIL).strftime("%Y-%m-%d %H:%M:%S")


# Devolve (início, fim exclusivo) em UTC: filtrar com coluna >= início e coluna < fim.
def periodo_em_utc(data_inicio: str | None, data_fim: str | None) -> tuple[str | None, str | None]:
    return _inicio_do_dia_em_utc(data_inicio, 0), _inicio_do_dia_em_utc(data_fim, 1)


def _inicio_do_dia_em_utc(valor: str | None, dias_depois: int) -> str | None:
    try:
        dia = date.fromisoformat(valor or "")
    except ValueError:
        return None
    inicio_local = datetime(dia.year, dia.month, dia.day, tzinfo=TZ_BRASIL) + timedelta(days=dias_depois)
    return inicio_local.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def fmt_cpf(cpf):
    if not cpf:
        return ""
    d = "".join(c for c in str(cpf) if c.isdigit())
    if len(d) != 11:
        return cpf
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def fmt_tel(tel):
    if not tel:
        return ""
    if tel.startswith("+") and not tel.startswith("+55"):
        return tel
    d = "".join(c for c in tel if c.isdigit())
    if d[:2] == "55" and len(d) > 11:
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return tel


def fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB".replace(".", ",")
    return f"{n / (1024 * 1024):.1f} MB".replace(".", ",")


_MIME_LABELS: dict[str, str] = {
    "application/pdf": "PDF",
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WebP",
    "image/gif": "GIF",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
    "text/plain": "TXT",
    "application/msword": "DOC",
    "application/vnd.oasis.opendocument.text": "ODT",
    "application/rtf": "RTF",
    "text/csv": "CSV",
    "application/vnd.ms-excel": "XLS",
    "application/vnd.oasis.opendocument.spreadsheet": "ODS",
    "image/bmp": "BMP",
    "image/tiff": "TIFF",
    "image/heic": "HEIC",
    "image/heif": "HEIF",
    "application/dicom": "DICOM",
    "application/zip": "ZIP",
}


def fmt_mime(mime: str) -> str:
    if mime in _MIME_LABELS:
        return _MIME_LABELS[mime]
    return mime.split("/")[-1].split(".")[-1].upper()
