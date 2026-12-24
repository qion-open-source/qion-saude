from pathlib import Path

import pytest

from app.repositories import implantacao as repo_impl
from app.services import arquivos_util
from app.services.implantacao import loader_paciente_anexos
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original"


def _criar_paciente_mapeado(db_conn, lote_id, id_legado="PAC1") -> int:
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '22334455667', 'pac@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='22334455667'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "pacientes", id_legado, paciente_id, db_conn)
    db_conn.commit()
    return paciente_id


def _criar_profissional_mapeado(db_conn, lote_id, id_legado="PROF1") -> int:
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '11223344556', 'p@t.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (last_insert_rowid(), 'p@t.com', ?)",
        (senha_hash,),
    )
    usuario_id = db_conn.execute("SELECT id FROM usuarios WHERE email='p@t.com'").fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "profissionais", id_legado, usuario_id, db_conn)
    db_conn.commit()
    return usuario_id


def test_anexo_valido_com_paciente_e_usuario_mapeados(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    paciente_id = _criar_paciente_mapeado(db_conn, lote_id)
    usuario_id = _criar_profissional_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;PROF1;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute(
        "SELECT paciente_id, criado_por, nome_arquivo_original, data_aquisicao FROM paciente_anexos"
    ).fetchone()
    assert row["paciente_id"] == paciente_id
    assert row["criado_por"] == usuario_id
    assert row["nome_arquivo_original"] == "receita.txt"
    assert row["data_aquisicao"] == "2020-01-01"

    destino = tmp_path / "dados" / "anexos" / str(paciente_id)
    arquivos = [p for p in destino.glob("*") if p.is_file()]
    assert len(arquivos) == 1
    assert manifesto_path.is_file()


def test_usuario_id_legado_vazio_grava_criado_por_nulo(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT criado_por FROM paciente_anexos").fetchone()
    assert row["criado_por"] is None


def test_usuario_id_legado_preenchido_e_nao_mapeado_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;INEXISTENTE;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_legado" for o in ocorrencias)


def test_paciente_id_legado_nao_mapeado_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["INEXISTENTE;;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "paciente_id_legado" for o in ocorrencias)


def test_data_aquisicao_vazia_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "data_aquisicao" for o in ocorrencias)


def test_data_aquisicao_fora_do_formato_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;01/01/2020;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "data_aquisicao" for o in ocorrencias)


def test_arquivo_ausente_no_pacote_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;inexistente.txt;inexistente.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "arquivo_origem" for o in ocorrencias)


def test_arquivo_ausente_com_nome_parecido_aponta_o_existente(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "relatorio.pdf").write_bytes(b"x")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;relatório.pdf;relatorio.pdf"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any("existe 'relatorio.pdf'" in o.mensagem for o in ocorrencias)


def test_extensao_fora_da_allowlist_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "malicioso.exe").write_bytes(b"MZ")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;malicioso.exe;malicioso.exe"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "nome_original" for o in ocorrencias)


def test_dry_run_nao_grava_arquivo_em_disco_nem_manifesto(tmp_path, db_conn, lote_id, monkeypatch):
    # Mesmo padrão de loader_agendamento_anexos: o INSERT ocorre na conexão da
    # etapa independente de --dry-run/--executar — quem garante que dry-run não
    # persiste nada é o rollback da transação do lote no orquestrador (ver
    # test_orquestrador.py::test_dry_run_com_paciente_anexo_nao_grava_arquivo_em_disco).
    # Este teste isolado do loader cobre só a parte que o loader controla
    # diretamente: nenhum arquivo físico e nenhum manifesto em --dry-run.
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    paciente_id = _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn, executar=False
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    destino = tmp_path / "dados" / "anexos" / str(paciente_id)
    assert not destino.is_dir()
    assert not manifesto_path.is_file()


def test_executar_grava_arquivo_e_registra_no_manifesto(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    paciente_id = _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-01-01;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn, executar=True
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 1
    destino = tmp_path / "dados" / "anexos" / str(paciente_id)
    arquivos = [p for p in destino.glob("*") if p.is_file()]
    assert len(arquivos) == 1
    assert manifesto_path.is_file()


def _preparar_arquivo_fora(tmp_path):
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (tmp_path / "fora.txt").write_bytes(b"segredo fora do pacote")
    return pasta_anexos_pacote


@pytest.mark.parametrize(
    "origem",
    ["../fora.txt", "ABSOLUTO", "sub/../../fora.txt", "..\\fora.txt"],
)
def test_arquivo_origem_fora_do_pacote_e_recusado(tmp_path, db_conn, lote_id, monkeypatch, origem):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = _preparar_arquivo_fora(tmp_path)
    origem = str(tmp_path / "fora.txt") if origem == "ABSOLUTO" else origem

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, [f"PAC1;PROF1;2020-01-01;{origem};fora.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    erros = [o for o in ocorrencias if o.severidade == "erro"]
    assert [o.campo for o in erros] == ["arquivo_origem"]
    assert "fora da subpasta anexos/" in erros[0].mensagem
    assert not list((tmp_path / "dados" / "anexos").glob("**/*.txt"))
    assert db_conn.execute("SELECT COUNT(*) AS n FROM paciente_anexos").fetchone()["n"] == 0


def test_arquivo_origem_fora_do_pacote_tambem_e_recusado_no_dry_run(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = _preparar_arquivo_fora(tmp_path)

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;PROF1;2020-01-01;../fora.txt;fora.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn, executar=False
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any("fora da subpasta anexos/" in o.mensagem for o in ocorrencias if o.severidade == "erro")


def test_arquivo_origem_em_subpasta_do_pacote_continua_aceito(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    (pasta_anexos_pacote / "sub").mkdir(parents=True)
    (pasta_anexos_pacote / "sub" / "ok.txt").write_bytes(b"dentro do pacote")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;PROF1;2020-01-01;sub/ok.txt;ok.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]


def test_data_aquisicao_sem_zeros_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;;2020-1-1;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "data_aquisicao" for o in ocorrencias)


def test_anexo_acima_do_limite_e_recusado_sem_ser_lido(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    monkeypatch.setattr(arquivos_util, "MAX_BYTES_POR_ARQUIVO", 5)
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "grande.pdf").write_bytes(b"%PDF-1.4 conteudo acima do limite")
    lidos = []
    ler_original = Path.read_bytes

    def _ler(caminho):
        lidos.append(caminho.name)
        return ler_original(caminho)

    monkeypatch.setattr(Path, "read_bytes", _ler)
    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, ["PAC1;PROF1;2020-01-01;grande.pdf;grande.pdf"])

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert [o.tipo for o in ocorrencias] == ["Arquivo excede o limite de 20 MB"]
    assert "grande.pdf" not in lidos


def test_anexo_repetido_no_arquivo_entra_uma_vez_com_aviso(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")
    linha = "PAC1;PROF1;2020-01-01;receita.txt;receita.txt"
    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, [linha, linha])

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 1}
    assert [(o.severidade, o.linha, o.tipo) for o in ocorrencias] == [
        ("aviso", 3, "Anexo repetido no arquivo — linha ignorada")
    ]
    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 1


def test_anexo_repetido_com_outra_grafia_do_caminho_entra_uma_vez(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_paciente_mapeado(db_conn, lote_id)
    _criar_profissional_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")
    linhas = ["PAC1;PROF1;2020-01-01;receita.txt;receita.txt", "PAC1;PROF1;2020-01-01;./receita.txt;receita.txt"]
    caminho_csv = escrever_csv(tmp_path, "10.csv", _CABECALHO, linhas)

    contagens, ocorrencias = loader_paciente_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 1}
    assert [(o.severidade, o.linha, o.tipo) for o in ocorrencias] == [
        ("aviso", 3, "Anexo repetido no arquivo — linha ignorada")
    ]
    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 1
