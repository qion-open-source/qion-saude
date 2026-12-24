import hashlib

from app.services.implantacao import pacote


def _pacote(pasta):
    for nome in pacote.ARQUIVOS_OBRIGATORIOS:
        (pasta / nome).write_bytes(f"cabecalho de {nome}\n".encode())
    return pasta


def test_calcular_hash_sem_anexos_continua_o_mesmo(tmp_path):
    esperado = hashlib.sha256()
    for nome in pacote.ARQUIVOS_OBRIGATORIOS:
        esperado.update(nome.encode("utf-8"))
        esperado.update(f"cabecalho de {nome}\n".encode())

    assert pacote.calcular_hash(_pacote(tmp_path)) == esperado.hexdigest()


def test_calcular_hash_muda_quando_um_anexo_muda(tmp_path):
    pasta = _pacote(tmp_path)
    (pasta / "anexos").mkdir()
    anexo = pasta / "anexos" / "exame.pdf"
    anexo.write_bytes(b"%PDF-1.4 pagina 1")
    antes = pacote.calcular_hash(pasta)

    anexo.write_bytes(b"%PDF-1.4 pagina 1 e pagina 2")

    assert pacote.calcular_hash(pasta) != antes


def test_calcular_hash_muda_quando_entra_um_anexo(tmp_path):
    pasta = _pacote(tmp_path)
    (pasta / "anexos" / "sub").mkdir(parents=True)
    antes = pacote.calcular_hash(pasta)

    (pasta / "anexos" / "sub" / "novo.pdf").write_bytes(b"%PDF-1.4")

    assert pacote.calcular_hash(pasta) != antes
