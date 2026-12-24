import pytest

from app.services.implantacao import parser


def test_ler_csv_arquivo_ausente(tmp_path):
    with pytest.raises(parser.ErroArquivoPacote, match="não encontrado"):
        list(parser.ler_csv(tmp_path / "faltante.csv", ["a", "b"]))


def test_ler_csv_cabecalho_invalido(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(b"a;c\n1;2\n")
    with pytest.raises(parser.ErroArquivoPacote, match="cabeçalho inválido"):
        list(parser.ler_csv(caminho, ["a", "b"]))


def test_ler_csv_encoding_invalido(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes("a;b\ncafé;2".encode("latin-1"))
    with pytest.raises(parser.ErroArquivoPacote, match="UTF-8"):
        list(parser.ler_csv(caminho, ["a", "b"]))


def test_ler_csv_numero_colunas_incorreto(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(b"a;b\n1;2;3\n")
    with pytest.raises(parser.ErroArquivoPacote, match="coluna"):
        list(parser.ler_csv(caminho, ["a", "b"]))


def test_ler_csv_ignora_linhas_vazias(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(b"a;b\n1;2\n\n3;4\n")
    linhas = list(parser.ler_csv(caminho, ["a", "b"]))
    assert len(linhas) == 2
    assert linhas[0] == (2, {"a": "1", "b": "2"})
    assert linhas[1] == (4, {"a": "3", "b": "4"})


def test_ler_csv_rfc4180_ponto_e_virgula_aspas_quebra_linha(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    conteudo = 'a;b\n"1;x";"linha um\nlinha dois"\n'
    caminho.write_bytes(conteudo.encode("utf-8-sig"))
    linhas = list(parser.ler_csv(caminho, ["a", "b"]))
    assert len(linhas) == 1
    numero, dados = linhas[0]
    assert dados["a"] == "1;x"
    assert dados["b"] == "linha um\nlinha dois"


def test_ler_csv_aceita_campo_de_200_mil_caracteres(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(("a;b\n1;" + "x" * 200_000 + "\n").encode())
    linhas = list(parser.ler_csv(caminho, ["a", "b"]))
    assert len(linhas[0][1]["b"]) == 200_000


def test_ler_csv_campo_acima_de_16_mb_informa_arquivo_e_linha(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(("a;b\n1;" + "x" * (16 * 1024 * 1024 + 1) + "\n").encode())
    with pytest.raises(parser.ErroArquivoPacote, match="arquivo.csv:2: campo maior que o limite de 16 MB"):
        list(parser.ler_csv(caminho, ["a", "b"]))


def test_ler_csv_lista_todas_as_linhas_com_numero_de_colunas_errado(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    caminho.write_bytes(b"a;b\n1;2\n3;4;5\n6;7\n8\n9;10;11\n")
    with pytest.raises(parser.ErroArquivoPacote) as excinfo:
        list(parser.ler_csv(caminho, ["a", "b"]))
    mensagem = str(excinfo.value)
    assert "3 linha(s)" in mensagem
    assert "3 (3)" in mensagem
    assert "5 (1)" in mensagem
    assert "6 (3)" in mensagem
    assert "aspas" in mensagem


def test_ler_csv_limita_a_lista_de_linhas_com_colunas_erradas(tmp_path):
    caminho = tmp_path / "arquivo.csv"
    linhas_erradas = "".join(f"{i};x;y\n" for i in range(25))
    caminho.write_bytes(("a;b\n" + linhas_erradas).encode())
    with pytest.raises(parser.ErroArquivoPacote) as excinfo:
        list(parser.ler_csv(caminho, ["a", "b"]))
    mensagem = str(excinfo.value)
    assert "25 linha(s)" in mensagem
    assert "e mais 5" in mensagem


def test_ler_csv_conteudo_le_bytes_com_o_nome_nas_mensagens():
    assert list(parser.ler_csv_conteudo("lista.csv", b"a;b\n1;2\n", ["a", "b"])) == [(2, {"a": "1", "b": "2"})]
    with pytest.raises(parser.ErroArquivoPacote, match="^lista.csv: cabeçalho inválido"):
        list(parser.ler_csv_conteudo("lista.csv", b"a;c\n1;2\n", ["a", "b"]))
