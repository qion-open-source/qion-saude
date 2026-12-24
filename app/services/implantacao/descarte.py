import csv
import io
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.services import auditoria
from app.services.implantacao import diagnostico

FRASE_CONFIRMACAO = "DESCARTAR LINHAS"
TAMANHO_MAXIMO_NOME = 120

# Ordem do pipeline: o arquivo de cima é lido antes dos que dependem dele.
ARQUIVOS = {
    "pessoas": "01_pessoas.csv",
    "pacientes": "02_pacientes.csv",
    "servicos": "03_servicos.csv",
    "operadoras": "09_operadoras.csv",
    "agendamentos": "04_agendamentos.csv",
    "agendamento_servicos": "05_agendamento_servicos.csv",
    "agendamento_anexos": "06_agendamento_anexos.csv",
    "prontuarios": "07_prontuarios.csv",
    "documentos": "08_documentos.csv",
    "paciente_anexos": "10_paciente_anexos.csv",
}
_CHAVES = {
    "01_pessoas.csv": "id_legado",
    "02_pacientes.csv": "id_legado",
    "03_servicos.csv": "codigo",
    "09_operadoras.csv": "id_legado",
    "04_agendamentos.csv": "id_legado",
}
_REFERENCIAS = {
    ("pacientes", "pessoa_id_legado"): "01_pessoas.csv",
    ("agendamentos", "paciente_id_legado"): "02_pacientes.csv",
    ("agendamentos", "operadora_id_legado"): "09_operadoras.csv",
    ("agendamento_servicos", "agendamento_id_legado"): "04_agendamentos.csv",
    ("agendamento_servicos", "servico_codigo"): "03_servicos.csv",
    ("agendamento_anexos", "agendamento_id_legado"): "04_agendamentos.csv",
    ("prontuarios", "agendamento_id_legado"): "04_agendamentos.csv",
    ("prontuarios", "paciente_id_legado"): "02_pacientes.csv",
    ("documentos", "pessoa_id_legado"): "01_pessoas.csv",
    ("paciente_anexos", "paciente_id_legado"): "02_pacientes.csv",
}
_ROTULOS = {arquivo: diagnostico.ROTULOS_ENTIDADE[entidade] for entidade, arquivo in ARQUIVOS.items()}
_MOTIVOS = {"erro": "erro da própria linha", "cascata": "depende de linha descartada"}
_TIPO_SEM_REGISTRO = "Tipo não registrado"
_BLOQUEIO_PROFISSIONAIS = (
    "Erro no DE-PARA dos profissionais (00): refaça o mapeamento. Esse erro não pode ser descartado."
)
_BLOQUEIO_ESTRUTURA = (
    "Erro de estrutura do pacote (arquivo ou cabeçalho): corrija o pacote e envie de novo. "
    "Esse erro não pode ser descartado."
)


@dataclass
class LinhaDescartada:
    arquivo: str
    linha: int
    motivo: str
    tipo: str
    cabecalho: str
    registro: str


@dataclass
class Plano:
    linhas: list[LinhaDescartada]
    bloqueios: list[str]


def _ler(caminho: Path) -> tuple[bytes, list[tuple[list[str], str]]]:
    conteudo = caminho.read_bytes()
    marca = b"\xef\xbb\xbf" if conteudo.startswith(b"\xef\xbb\xbf") else b""
    texto = conteudo[len(marca) :].decode("utf-8")
    fisicas = io.StringIO(texto).readlines()
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    registros: list[tuple[list[str], str]] = []
    inicio = 0
    for valores in leitor:
        registros.append((valores, "".join(fisicas[inicio : leitor.line_num])))
        inicio = leitor.line_num
    return marca, registros


def _bloqueio(oc: dict) -> str | None:
    if oc["entidade"] == "profissionais":
        return _BLOQUEIO_PROFISSIONAIS
    if oc["entidade"] not in ARQUIVOS or not oc["linha"]:
        return _BLOQUEIO_ESTRUTURA
    return None


def _cascata(entidade: str, oc: dict, linha: dict[str, str], descartadas: dict[str, set[str]]) -> bool:
    campo = oc["campo"] or ""
    pai = _REFERENCIAS.get((entidade, campo))
    if pai is None or not (oc["tipo"] or "").startswith(f"{campo} não encontrado"):
        return False
    return linha[campo].strip() in descartadas.get(pai, set())


def planejar(pasta: Path, ocorrencias: list[dict]) -> Plano:
    erros = [oc for oc in ocorrencias if oc["severidade"] == "erro"]
    bloqueios = sorted({motivo for motivo in map(_bloqueio, erros) if motivo})
    if bloqueios:
        return Plano([], bloqueios)

    por_linha: dict[tuple[str, int], list[dict]] = {}
    for oc in erros:
        por_linha.setdefault((oc["entidade"], oc["linha"]), []).append(oc)

    linhas: list[LinhaDescartada] = []
    descartadas: dict[str, set[str]] = {}
    for entidade, arquivo in ARQUIVOS.items():
        numeros = sorted(numero for nome, numero in por_linha if nome == entidade)
        if not numeros:
            continue
        _marca, registros = _ler(pasta / arquivo)
        colunas = [coluna.strip() for coluna in registros[0][0]]
        for numero in numeros:
            if numero > len(registros) or numero < 2:
                aviso = f"{arquivo}: a linha {numero} não existe no arquivo. Valide o pacote de novo."
                return Plano([], [aviso])
            valores, bruto = registros[numero - 1]
            linha = dict(zip(colunas, valores, strict=True))
            erros_linha = por_linha[(entidade, numero)]
            cascata = all(_cascata(entidade, oc, linha, descartadas) for oc in erros_linha)
            if arquivo in _CHAVES:
                descartadas.setdefault(arquivo, set()).add(linha[_CHAVES[arquivo]].strip())
            tipos = dict.fromkeys(oc["tipo"] or _TIPO_SEM_REGISTRO for oc in erros_linha)
            linhas.append(
                LinhaDescartada(
                    arquivo, numero, "cascata" if cascata else "erro", " | ".join(tipos), registros[0][1], bruto
                )
            )
    return Plano(linhas, [])


def resumir(plano: Plano) -> list[dict]:
    contagem: dict[str, dict[str, int]] = {}
    for item in plano.linhas:
        contagem.setdefault(item.arquivo, {"erro": 0, "cascata": 0})[item.motivo] += 1
    return [{"arquivo": _ROTULOS[arquivo], **valores} for arquivo, valores in contagem.items()]


def gravar(pasta: Path, conteudos: dict[str, bytes]) -> None:
    for arquivo, conteudo in conteudos.items():
        temporario = pasta / f"{arquivo}.tmp"
        temporario.write_bytes(conteudo)
        temporario.replace(pasta / arquivo)


def aplicar(pasta: Path, plano: Plano) -> dict[str, bytes]:
    remover: dict[str, set[int]] = {}
    for item in plano.linhas:
        remover.setdefault(item.arquivo, set()).add(item.linha)
    originais: dict[str, bytes] = {}
    novos: dict[str, bytes] = {}
    for arquivo, numeros in remover.items():
        originais[arquivo] = (pasta / arquivo).read_bytes()
        marca, registros = _ler(pasta / arquivo)
        mantidos = (bruto for numero, (_valores, bruto) in enumerate(registros, start=1) if numero not in numeros)
        novos[arquivo] = marca + "".join(mantidos).encode("utf-8")
    gravar(pasta, novos)
    return originais


def registrar(
    lote_id: int,
    hashes: tuple[str, str],
    autorizado_por: str,
    usuario_id: int,
    plano: Plano,
    conn: sqlite3.Connection,
) -> int:
    linhas_erro = sum(1 for item in plano.linhas if item.motivo == "erro")
    linhas_cascata = len(plano.linhas) - linhas_erro
    descarte_id = repo_impl.criar_descarte(
        lote_id, hashes[0], hashes[1], autorizado_por, usuario_id, linhas_erro, linhas_cascata, conn
    )
    for item in plano.linhas:
        repo_impl.registrar_linha_descartada(
            descarte_id, item.arquivo, item.linha, item.motivo, item.tipo, item.cabecalho, item.registro, conn
        )
    por_arquivo = ", ".join(f"{r['arquivo']}: {r['erro'] + r['cascata']}" for r in resumir(plano))
    auditoria.registrar(
        conn,
        usuario_id,
        "CREATE",
        "implantacao_descartes",
        descarte_id,
        depois={
            "lote_id": lote_id,
            "autorizado_por": autorizado_por,
            "linhas_erro": linhas_erro,
            "linhas_cascata": linhas_cascata,
            "por_arquivo": por_arquivo,
        },
        origem="ui",
    )
    return descarte_id


def _com_fim(texto: str, fim: str) -> str:
    return texto if texto.endswith("\n") else texto + fim


def arquivo_linhas(linhas: list[dict]) -> bytes:
    por_arquivo: dict[str, list[dict]] = {}
    for item in linhas:
        por_arquivo.setdefault(item["arquivo"], []).append(item)
    motivos = io.StringIO()
    escritor = csv.writer(motivos, delimiter=";", lineterminator="\r\n")
    escritor.writerow(("arquivo", "linha", "motivo", "tipo"))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for arquivo, itens in por_arquivo.items():
            cabecalho = itens[0]["cabecalho"]
            fim = "\r\n" if cabecalho.endswith("\r\n") else "\n"
            corpo = _com_fim(cabecalho, fim) + "".join(_com_fim(item["registro"], fim) for item in itens)
            zf.writestr(arquivo, ("﻿" + corpo).encode("utf-8"))
            for item in itens:
                escritor.writerow((arquivo, item["linha"], _MOTIVOS[item["motivo"]], item["tipo"]))
        zf.writestr("motivos.csv", ("﻿" + motivos.getvalue()).encode("utf-8"))
    return buffer.getvalue()
