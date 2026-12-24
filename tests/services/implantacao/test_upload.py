import io
import os
import threading
import time
import zipfile

import pytest

from app.services.implantacao import upload as svc_upload


def _zip_bytes(arquivos: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    return buffer.getvalue()


def _enviar_zip_em_chunks(uuid: str, conteudo_zip: bytes, tamanho_chunk: int = 50) -> None:
    for numero, inicio in enumerate(range(0, len(conteudo_zip), tamanho_chunk)):
        svc_upload.salvar_chunk(uuid, numero, conteudo_zip[inicio : inicio + tamanho_chunk])


@pytest.fixture
def pasta_dados(tmp_path, monkeypatch):
    monkeypatch.setattr(svc_upload, "pasta_quion", lambda: tmp_path)
    return tmp_path


def test_iniciar_pacote_cria_pasta_chunks(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    assert len(uuid) == 32
    pasta_chunks = pasta_dados / "tmp" / "implantacao" / uuid / "chunks"
    assert pasta_chunks.is_dir()
    assert list(pasta_chunks.iterdir()) == []


def test_proximo_numero_esperado_zero_sem_chunks(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    assert svc_upload.proximo_numero_esperado(uuid) == 0


def test_salvar_chunk_sequencial_grava_arquivos_numerados(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"aaa")
    svc_upload.salvar_chunk(uuid, 1, b"bbb")
    assert svc_upload.proximo_numero_esperado(uuid) == 2
    pasta_chunks = pasta_dados / "tmp" / "implantacao" / uuid / "chunks"
    assert (pasta_chunks / "000000.part").read_bytes() == b"aaa"
    assert (pasta_chunks / "000001.part").read_bytes() == b"bbb"
    nomes = sorted(p.name for p in pasta_chunks.glob("*.part"))
    assert nomes == ["000000.part", "000001.part"]


def test_salvar_chunk_reenvio_do_ultimo_e_idempotente(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"aaa")
    svc_upload.salvar_chunk(uuid, 1, b"bbb")
    svc_upload.salvar_chunk(uuid, 1, b"bbb-retry")
    pasta_chunks = pasta_dados / "tmp" / "implantacao" / uuid / "chunks"
    assert (pasta_chunks / "000001.part").read_bytes() == b"bbb-retry"
    assert svc_upload.proximo_numero_esperado(uuid) == 2


def test_salvar_chunk_fora_de_ordem_levanta_erro(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    with pytest.raises(svc_upload.ChunkForaDeOrdem):
        svc_upload.salvar_chunk(uuid, 5, b"x")


def test_salvar_chunk_numero_anterior_ao_ultimo_levanta_erro(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"aaa")
    svc_upload.salvar_chunk(uuid, 1, b"bbb")
    svc_upload.salvar_chunk(uuid, 2, b"ccc")
    with pytest.raises(svc_upload.ChunkForaDeOrdem):
        svc_upload.salvar_chunk(uuid, 0, b"aaa-retry")


def test_salvar_chunk_excede_tamanho_maximo_levanta_erro(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    conteudo = b"x" * (svc_upload.TAMANHO_MAXIMO_CHUNK + 1)
    with pytest.raises(svc_upload.ChunkMuitoGrande):
        svc_upload.salvar_chunk(uuid, 0, conteudo)
    pasta_chunks = pasta_dados / "tmp" / "implantacao" / uuid / "chunks"
    assert list(pasta_chunks.glob("*.part")) == []


def test_salvar_chunk_pacote_desconhecido_levanta_erro(pasta_dados):
    with pytest.raises(svc_upload.PacoteDesconhecido):
        svc_upload.salvar_chunk("uuid-inexistente", 0, b"x")
    with pytest.raises(svc_upload.PacoteDesconhecido):
        svc_upload.proximo_numero_esperado("uuid-inexistente")


def test_concatenar_e_extrair_pacote_valido(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    zip_bytes = _zip_bytes({"ok.txt": b"conteudo ok"})
    _enviar_zip_em_chunks(uuid, zip_bytes)

    pasta_extraida = svc_upload.concatenar_e_extrair(uuid)

    pasta_pacote = pasta_dados / "tmp" / "implantacao" / uuid
    assert pasta_extraida == pasta_pacote / "extraido"
    assert (pasta_extraida / "ok.txt").read_bytes() == b"conteudo ok"
    assert not (pasta_pacote / "chunks").exists()
    assert (pasta_pacote / "pacote.zip").is_file()


def test_concatenar_e_extrair_sem_nenhum_chunk_levanta_erro(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    with pytest.raises(svc_upload.PacoteVazio):
        svc_upload.concatenar_e_extrair(uuid)


def test_concatenar_e_extrair_pacote_desconhecido_levanta_erro(pasta_dados):
    with pytest.raises(svc_upload.PacoteDesconhecido):
        svc_upload.concatenar_e_extrair("uuid-inexistente")


def test_concatenar_e_extrair_protege_contra_zip_slip(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("../evil.txt", b"malicioso")
    _enviar_zip_em_chunks(uuid, buffer.getvalue())

    with pytest.raises(svc_upload.PacoteInseguro):
        svc_upload.concatenar_e_extrair(uuid)

    assert not (pasta_dados / "evil.txt").exists()
    pasta_extraida = pasta_dados / "tmp" / "implantacao" / uuid / "extraido"
    assert not pasta_extraida.exists() or list(pasta_extraida.iterdir()) == []


def test_concatenar_e_extrair_espaco_insuficiente_levanta_erro(pasta_dados, monkeypatch):
    uuid = svc_upload.iniciar_pacote()
    zip_bytes = _zip_bytes({"arquivo.txt": b"x" * 5000})
    _enviar_zip_em_chunks(uuid, zip_bytes)
    monkeypatch.setattr(svc_upload.shutil, "disk_usage", lambda _: (1000, 0, 1))

    with pytest.raises(svc_upload.EspacoInsuficiente):
        svc_upload.concatenar_e_extrair(uuid)

    assert (pasta_dados / "tmp" / "implantacao" / uuid / "pacote.zip").is_file()


def test_concatenar_e_extrair_e_idempotente_apos_sucesso(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    zip_bytes = _zip_bytes({"ok.txt": b"conteudo"})
    _enviar_zip_em_chunks(uuid, zip_bytes)

    primeira = svc_upload.concatenar_e_extrair(uuid)
    segunda = svc_upload.concatenar_e_extrair(uuid)

    assert primeira == segunda


def test_remover_pacote_apaga_pasta_inteira(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"conteudo")
    pasta_pacote = pasta_dados / "tmp" / "implantacao" / uuid

    svc_upload.remover_pacote(uuid)

    assert not pasta_pacote.exists()


def test_remover_pacote_uuid_inexistente_nao_gera_erro(pasta_dados):
    svc_upload.remover_pacote("uuid-que-nunca-existiu")


def _envelhecer(caminho, dias):
    """Recua o mtime/atime de um arquivo ou pasta para simular passagem de tempo."""
    antigo = time.time() - dias * 86400 - 60  # margem de segurança
    os.utime(caminho, (antigo, antigo))


def test_limpar_temporarios_expirados_sem_pasta_base_retorna_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(svc_upload, "pasta_quion", lambda: tmp_path / "nunca-usada")
    assert svc_upload.limpar_temporarios_expirados() == 0


def test_limpar_temporarios_expirados_preserva_pasta_recente(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"conteudo")

    assert svc_upload.limpar_temporarios_expirados() == 0
    assert (pasta_dados / "tmp" / "implantacao" / uuid).exists()


def test_limpar_temporarios_expirados_remove_pasta_sem_atividade_recente(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"conteudo")
    pasta_pacote = pasta_dados / "tmp" / "implantacao" / uuid
    for caminho in (pasta_pacote, *pasta_pacote.rglob("*")):
        _envelhecer(caminho, dias=8)

    removidos = svc_upload.limpar_temporarios_expirados()

    assert removidos == 1
    assert not pasta_pacote.exists()


def test_limpar_temporarios_expirados_usa_mtime_mais_recente_da_arvore(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"conteudo")
    pasta_pacote = pasta_dados / "tmp" / "implantacao" / uuid
    for caminho in (pasta_pacote, *pasta_pacote.rglob("*")):
        _envelhecer(caminho, dias=8)
    # A pasta raiz e o chunk são "antigos", mas o pacote já foi extraído recentemente
    # (arquivo novo dentro de extraido/) — não deve ser removido.
    pasta_extraida = pasta_pacote / "extraido"
    pasta_extraida.mkdir()
    (pasta_extraida / "00_profissionais.csv").write_bytes(b"conteudo novo")

    assert svc_upload.limpar_temporarios_expirados() == 0
    assert pasta_pacote.exists()


def test_limpar_temporarios_expirados_remove_so_pacotes_vencidos_entre_varios(pasta_dados):
    uuid_antigo = svc_upload.iniciar_pacote()
    uuid_novo = svc_upload.iniciar_pacote()
    pasta_antiga = pasta_dados / "tmp" / "implantacao" / uuid_antigo
    for caminho in (pasta_antiga, *pasta_antiga.rglob("*")):
        _envelhecer(caminho, dias=10)

    removidos = svc_upload.limpar_temporarios_expirados()

    assert removidos == 1
    assert not pasta_antiga.exists()
    assert (pasta_dados / "tmp" / "implantacao" / uuid_novo).exists()


def test_limpar_temporarios_expirados_aceita_dias_customizado(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    pasta_pacote = pasta_dados / "tmp" / "implantacao" / uuid
    for caminho in (pasta_pacote, *pasta_pacote.rglob("*")):
        _envelhecer(caminho, dias=2)

    assert svc_upload.limpar_temporarios_expirados(dias=7) == 0
    assert svc_upload.limpar_temporarios_expirados(dias=1) == 1


def test_concatenar_e_extrair_arquivo_que_nao_e_zip_levanta_erro(pasta_dados):
    uuid = svc_upload.iniciar_pacote()
    svc_upload.salvar_chunk(uuid, 0, b"isto nao e um zip")
    with pytest.raises(svc_upload.PacoteInvalido):
        svc_upload.concatenar_e_extrair(uuid)
    assert not (pasta_dados / "tmp" / "implantacao" / uuid / "extraido").exists()


def test_mensagem_de_espaco_insuficiente_termina_com_ponto(pasta_dados, monkeypatch):
    uuid = svc_upload.iniciar_pacote()
    _enviar_zip_em_chunks(uuid, _zip_bytes({"arquivo.txt": b"x" * 5000}))
    monkeypatch.setattr(svc_upload.shutil, "disk_usage", lambda _: (1000, 0, 1))

    with pytest.raises(svc_upload.EspacoInsuficiente) as exc:
        svc_upload.concatenar_e_extrair(uuid)

    assert str(exc.value).endswith(".")


def test_espaco_e_conferido_pelo_tamanho_descompactado(pasta_dados, monkeypatch):
    uuid = svc_upload.iniciar_pacote()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("repetitivo.txt", b"x" * 5_000_000)
    _enviar_zip_em_chunks(uuid, buffer.getvalue(), tamanho_chunk=1_000_000)
    # 20% do disco fica abaixo do limite; o .zip tem poucos KB, mas descompactado passa de 5 MB.
    monkeypatch.setattr(svc_upload.shutil, "disk_usage", lambda _: (1000, 0, 1_000_000))

    with pytest.raises(svc_upload.EspacoInsuficiente):
        svc_upload.concatenar_e_extrair(uuid)

    assert not (pasta_dados / "tmp" / "implantacao" / uuid / "extraido").exists()


# Item 24.143: a extração que para no meio (disco cheio, serviço reiniciado) não vale como pasta pronta.
def test_extracao_interrompida_nao_vale_como_pasta_pronta(pasta_dados, monkeypatch):
    uuid = svc_upload.iniciar_pacote()
    _enviar_zip_em_chunks(uuid, _zip_bytes({"a.txt": b"a", "b.txt": b"b"}))
    original = svc_upload._extrair_com_protecao

    def _para_no_meio(caminho_zip, destino):
        (destino / "a.txt").write_bytes(b"a")
        raise OSError("disco cheio no meio da extração")

    monkeypatch.setattr(svc_upload, "_extrair_com_protecao", _para_no_meio)
    with pytest.raises(OSError):
        svc_upload.concatenar_e_extrair(uuid)
    monkeypatch.setattr(svc_upload, "_extrair_com_protecao", original)

    pasta_extraida = svc_upload.concatenar_e_extrair(uuid)

    assert sorted(p.name for p in pasta_extraida.iterdir()) == ["a.txt", "b.txt"]
    assert not (pasta_extraida.parent / "extraido.tmp").exists()


# Item 24.143: com a extração em segundo plano, outra rota pode pedir a mesma pasta no meio; ela espera a inteira.
def test_segunda_chamada_espera_a_extracao_em_andamento(pasta_dados, monkeypatch):
    uuid = svc_upload.iniciar_pacote()
    _enviar_zip_em_chunks(uuid, _zip_bytes({"a.txt": b"a", "b.txt": b"b"}))
    original = svc_upload._extrair_com_protecao
    comecou = threading.Event()
    pode_continuar = threading.Event()
    resultados = {}

    def _extrair_devagar(caminho_zip, destino):
        (destino / "a.txt").write_bytes(b"a")
        comecou.set()
        pode_continuar.wait(timeout=5)
        original(caminho_zip, destino)

    def _chamar(nome):
        resultados[nome] = sorted(p.name for p in svc_upload.concatenar_e_extrair(uuid).iterdir())

    monkeypatch.setattr(svc_upload, "_extrair_com_protecao", _extrair_devagar)
    primeira = threading.Thread(target=_chamar, args=("primeira",))
    primeira.start()
    assert comecou.wait(timeout=5), "a primeira extração não começou a tempo"
    segunda = threading.Thread(target=_chamar, args=("segunda",))
    segunda.start()
    segunda.join(timeout=0.2)
    segunda_esperou = segunda.is_alive()
    pode_continuar.set()
    primeira.join(timeout=5)
    segunda.join(timeout=5)

    assert segunda_esperou
    assert resultados == {"primeira": ["a.txt", "b.txt"], "segunda": ["a.txt", "b.txt"]}
