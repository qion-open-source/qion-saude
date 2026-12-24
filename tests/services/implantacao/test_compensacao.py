from app.services.implantacao import compensacao


def test_caminho_manifesto_usa_lote_id(tmp_path):
    caminho = compensacao.caminho_manifesto(42, tmp_path)
    assert caminho.name == "implantacao_42.compensacao.json"


def test_ler_manifesto_inexistente_retorna_lista_vazia(tmp_path):
    assert compensacao.ler(tmp_path / "nao_existe.json") == []


def test_registrar_e_ler_manifesto(tmp_path):
    caminho = tmp_path / "manifesto.json"
    compensacao.registrar(caminho, ["a.txt", "b.txt"])
    assert compensacao.ler(caminho) == ["a.txt", "b.txt"]


def test_limpar_arquivos_remove_arquivos_listados(tmp_path):
    arquivo = tmp_path / "arquivo.txt"
    arquivo.write_bytes(b"conteudo")
    compensacao.limpar_arquivos([str(arquivo)])
    assert not arquivo.exists()


def test_limpar_arquivos_ignora_inexistentes(tmp_path):
    compensacao.limpar_arquivos([str(tmp_path / "nao_existe.txt")])
