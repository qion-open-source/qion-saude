import shutil
import threading
import time
import zipfile
from pathlib import Path
from uuid import uuid4

from app.sync.paths_frozen import pasta_quion

TAMANHO_MAXIMO_CHUNK = 8 * 1024 * 1024
DIAS_RETENCAO_TEMPORARIOS = 7  # D10 — especificacao_rotinas_importacao_autonoma.md §5


class ErroUploadPacote(Exception):
    pass


class PacoteDesconhecido(ErroUploadPacote):
    pass


class PacoteVazio(ErroUploadPacote):
    pass


class ChunkForaDeOrdem(ErroUploadPacote):
    pass


class ChunkMuitoGrande(ErroUploadPacote):
    pass


class EspacoInsuficiente(ErroUploadPacote):
    pass


class PacoteInseguro(ErroUploadPacote):
    pass


class PacoteInvalido(ErroUploadPacote):
    pass


def _pasta_base() -> Path:
    return pasta_quion() / "tmp" / "implantacao"


def _pasta_chunks(uuid: str) -> Path:
    pasta = _pasta_base() / uuid / "chunks"
    if not pasta.is_dir():
        raise PacoteDesconhecido(f"Pacote desconhecido: {uuid}")
    return pasta


TAMANHO_MAXIMO_ORIGEM = 80


# Item 24.45: a origem dos dados escolhida no DE-PARA fica com o pacote, para o descarte e a execução usarem a mesma.
def _caminho_origem(uuid: str) -> Path:
    pasta = _pasta_base() / uuid
    if not pasta.is_dir():
        raise PacoteDesconhecido(f"Pacote desconhecido: {uuid}")
    return pasta / "origem.txt"


def gravar_origem(uuid: str, origem: str) -> None:
    _caminho_origem(uuid).write_text(origem, encoding="utf-8")


def ler_origem(uuid: str) -> str | None:
    caminho = _caminho_origem(uuid)
    return caminho.read_text(encoding="utf-8") if caminho.is_file() else None


def iniciar_pacote() -> str:
    uuid = uuid4().hex
    (_pasta_base() / uuid / "chunks").mkdir(parents=True, exist_ok=True)
    return uuid


def proximo_numero_esperado(uuid: str) -> int:
    return len(list(_pasta_chunks(uuid).glob("*.part")))


def salvar_chunk(uuid: str, numero: int, conteudo: bytes) -> None:
    if len(conteudo) > TAMANHO_MAXIMO_CHUNK:
        raise ChunkMuitoGrande(f"Chunk excede o limite de {TAMANHO_MAXIMO_CHUNK} bytes")
    pasta = _pasta_chunks(uuid)
    esperado = proximo_numero_esperado(uuid)
    # Reenvio do último chunk (ACK perdido) é tolerado -- é o que torna o
    # protocolo resumível de fato, não apenas em partes (§3 do prompt).
    if numero != esperado and numero != esperado - 1:
        raise ChunkForaDeOrdem(f"Chunk fora de ordem: esperado {esperado}, recebido {numero}")
    (pasta / f"{numero:06d}.part").write_bytes(conteudo)


def _extrair_com_protecao(caminho_zip: Path, destino: Path) -> None:
    destino_resolvido = destino.resolve()
    with zipfile.ZipFile(caminho_zip) as zf:
        for membro in zf.infolist():
            caminho_membro = (destino / membro.filename).resolve()
            if not caminho_membro.is_relative_to(destino_resolvido):
                raise PacoteInseguro(f"Entrada de arquivo insegura no pacote: {membro.filename}")
        zf.extractall(destino)


# Item 24.143: uma extração por vez; quem chega durante outra espera e recebe a pasta já inteira.
_trava_extracao = threading.Lock()


def concatenar_e_extrair(uuid: str) -> Path:
    pasta = _pasta_base() / uuid
    pasta_extraida = pasta / "extraido"
    if pasta_extraida.is_dir() and any(pasta_extraida.iterdir()):
        return pasta_extraida
    with _trava_extracao:
        if pasta_extraida.is_dir() and any(pasta_extraida.iterdir()):
            return pasta_extraida
        return _concatenar_e_extrair(uuid, pasta, pasta_extraida)


def _concatenar_e_extrair(uuid: str, pasta: Path, pasta_extraida: Path) -> Path:
    caminho_zip = pasta / "pacote.zip"
    if not caminho_zip.is_file():
        pasta_chunks = _pasta_chunks(uuid)
        partes = sorted(pasta_chunks.glob("*.part"))
        if not partes:
            raise PacoteVazio("Nenhum chunk recebido para este pacote")
        caminho_tmp = pasta / "pacote.zip.tmp"
        with caminho_tmp.open("wb") as destino:
            for parte in partes:
                with parte.open("rb") as origem:
                    shutil.copyfileobj(origem, destino)
        caminho_tmp.rename(caminho_zip)
        shutil.rmtree(pasta_chunks)

    # Item 24.6: o espaço vem do tamanho descompactado; o do .zip engana com conteúdo que comprime bem.
    try:
        with zipfile.ZipFile(caminho_zip) as zf:
            tamanho_extraido = sum(membro.file_size for membro in zf.infolist())
    except zipfile.BadZipFile as exc:
        raise PacoteInvalido("O arquivo enviado não é um .zip válido.") from exc
    total, _usado, livre = shutil.disk_usage(pasta_quion())
    limite = max(total * 0.20, tamanho_extraido * 2)
    if livre < limite:
        raise EspacoInsuficiente(
            f"Espaço em disco insuficiente para extrair o pacote "
            f"({tamanho_extraido} bytes descompactados; livre {livre} bytes, mínimo exigido {int(limite)} bytes)."
        )

    # Item 24.143: a extração vai para uma pasta à parte e só ganha o nome final inteira; a interrompida não vale.
    pasta_temporaria = pasta / "extraido.tmp"
    shutil.rmtree(pasta_temporaria, ignore_errors=True)
    pasta_temporaria.mkdir()
    try:
        _extrair_com_protecao(caminho_zip, pasta_temporaria)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(pasta_temporaria, ignore_errors=True)
        raise PacoteInvalido("O arquivo enviado não é um .zip válido.") from exc
    except Exception:
        shutil.rmtree(pasta_temporaria, ignore_errors=True)
        raise
    shutil.rmtree(pasta_extraida, ignore_errors=True)
    pasta_temporaria.rename(pasta_extraida)
    return pasta_extraida


def remover_pacote(uuid: str) -> None:
    """Remove por completo a pasta temporária de um pacote (tmp/implantacao/<uuid>/) — usada
    pela rota POST /pacotes/{uuid}/executar após uma migração --executar bem-sucedida (achado
    coevolutivo: a especificação descreve essa remoção como já implementada; não estava).
    Idempotente: uuid
    desconhecido ou pasta já removida não geram erro."""
    shutil.rmtree(_pasta_base() / uuid, ignore_errors=True)


def limpar_temporarios_expirados(dias: int = DIAS_RETENCAO_TEMPORARIOS) -> int:
    """Remove pastas de pacotes temporários (tmp/implantacao/<uuid>/) sem nenhuma atividade
    há mais de `dias` dias corridos (D10). "Atividade" é o mtime mais recente entre a própria
    pasta e qualquer arquivo dentro dela, recursivamente — assim um upload em andamento ou um
    pacote extraído recentemente nunca é removido só por ter sido *criado* há muito tempo.
    Não há hoje vínculo persistido entre uma pasta e o status do lote que ela originou (achado
    coevolutivo da limpeza por retenção na fase 8 da implantação autônoma)
    — a idade em disco é o único critério disponível, e cobre igualmente pacotes
    abandonados, falhos e (até a correção futura ali descrita) concluídos com sucesso.
    Retorna o número de pastas removidas."""
    base = _pasta_base()
    if not base.is_dir():
        return 0

    limite = time.time() - dias * 86400
    removidos = 0
    for pasta in base.iterdir():
        if not pasta.is_dir():
            continue
        try:
            ultimo_mtime = max(
                (caminho.stat().st_mtime for caminho in (pasta, *pasta.rglob("*"))),
                default=pasta.stat().st_mtime,
            )
            if ultimo_mtime < limite:
                shutil.rmtree(pasta)
                removidos += 1
        except OSError:
            # Pasta alterada/removida concorrentemente, ou erro de permissão — não pode
            # interromper a varredura das demais pastas.
            continue
    return removidos
