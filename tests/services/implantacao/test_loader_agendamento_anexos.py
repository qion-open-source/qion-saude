import io
from pathlib import Path

import pillow_heif
import pytest
from PIL import Image

from app.repositories import implantacao as repo_impl
from app.services import arquivos_util
from app.services.implantacao import loader_agendamento_anexos
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

pillow_heif.register_heif_opener()

_CABECALHO = "agendamento_id_legado;arquivo_origem;nome_original"


def _gerar_imagem(formato: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color="red").save(buf, format=formato)
    return buf.getvalue()


def _criar_agendamento_mapeado(db_conn, lote_id, id_legado="AG1") -> tuple[int, int]:
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '11223344556', 'p@t.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', ?)", (senha_hash,))
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '22334455667', 'pac@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='22334455667'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    usuario_id = db_conn.execute("SELECT id FROM usuarios").fetchone()["id"]
    db_conn.execute(
        """INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
           VALUES (?, ?, 'atendimento', '2020-01-01 10:00:00', '2020-01-01 11:00:00', 'concluido')""",
        (usuario_id, paciente_id),
    )
    agendamento_id = db_conn.execute("SELECT id FROM agendamentos").fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "agendamentos", id_legado, agendamento_id, db_conn)
    db_conn.commit()
    return agendamento_id, paciente_id


def test_salva_anexo_e_registra_no_banco(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    agendamento_id, paciente_id = _criar_agendamento_mapeado(db_conn, lote_id)

    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;receita.txt;receita.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT agendamento_id, nome_arquivo_original FROM agendamento_anexos").fetchone()
    assert row["agendamento_id"] == agendamento_id
    assert row["nome_arquivo_original"] == "receita.txt"

    destino = tmp_path / "dados" / "anexos" / str(paciente_id)
    arquivos = [p for p in destino.glob("*") if p.is_file()]
    assert len(arquivos) == 1
    assert manifesto_path.is_file()


def test_arquivo_ausente_no_pacote_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;inexistente.txt;inexistente.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "arquivo_origem" for o in ocorrencias)


def test_arquivo_ausente_com_nome_parecido_aponta_o_existente(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "relatorio.pdf").write_bytes(b"x")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;relatório.pdf;relatorio.pdf"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any("existe 'relatorio.pdf'" in o.mensagem for o in ocorrencias)


def test_agendamento_nao_encontrado_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "a.txt").write_bytes(b"x")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["INEXISTENTE;a.txt;a.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "agendamento_id_legado" for o in ocorrencias)


def test_extensao_fora_da_allowlist_gera_erro(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "malicioso.exe").write_bytes(b"MZ")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;malicioso.exe;malicioso.exe"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "nome_original" for o in ocorrencias)


def test_manifesto_acumula_arquivos_gravados(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "a.txt").write_bytes(b"conteudo a")
    (pasta_anexos_pacote / "b.txt").write_bytes(b"conteudo b")

    caminho_csv = escrever_csv(
        tmp_path,
        "06.csv",
        _CABECALHO,
        [
            "AG1;a.txt;a.txt",
            "AG1;b.txt;b.txt",
        ],
    )
    manifesto_path = tmp_path / "manifesto.json"

    loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    import json

    gravados = json.loads(manifesto_path.read_text(encoding="utf-8"))
    assert len(gravados) == 2


def test_extensao_alias_jpeg_e_aceita(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "foto.jpeg").write_bytes(_gerar_imagem("JPEG"))

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;foto.jpeg;foto.jpeg"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]


def test_extensao_alias_tif_e_aceita(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "raiox.tif").write_bytes(_gerar_imagem("TIFF"))

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;raiox.tif;raiox.tif"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]


def test_extensao_alias_heif_e_aceita(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "scan.heif").write_bytes(_gerar_imagem("HEIF"))

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;scan.heif;scan.heif"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]


def test_extensao_nao_homologada_continua_rejeitada(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "imagem.svg").write_bytes(b"<svg></svg>")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;imagem.svg;imagem.svg"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "nome_original" for o in ocorrencias)


def test_extensao_alias_com_conteudo_forjado_e_rejeitada_por_assinatura(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "falso.jpeg").write_bytes(b"nao e uma imagem de verdade")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;falso.jpeg;falso.jpeg"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "arquivo_origem" for o in ocorrencias)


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
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = _preparar_arquivo_fora(tmp_path)
    origem = str(tmp_path / "fora.txt") if origem == "ABSOLUTO" else origem

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, [f"AG1;{origem};fora.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    erros = [o for o in ocorrencias if o.severidade == "erro"]
    assert [o.campo for o in erros] == ["arquivo_origem"]
    assert "fora da subpasta anexos/" in erros[0].mensagem
    assert not list((tmp_path / "dados" / "anexos").glob("**/*.txt"))
    assert db_conn.execute("SELECT COUNT(*) AS n FROM agendamento_anexos").fetchone()["n"] == 0


def test_arquivo_origem_fora_do_pacote_tambem_e_recusado_no_dry_run(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = _preparar_arquivo_fora(tmp_path)

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;../fora.txt;fora.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn, executar=False
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any("fora da subpasta anexos/" in o.mensagem for o in ocorrencias if o.severidade == "erro")


def test_arquivo_origem_em_subpasta_do_pacote_continua_aceito(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    (pasta_anexos_pacote / "sub").mkdir(parents=True)
    (pasta_anexos_pacote / "sub" / "ok.txt").write_bytes(b"dentro do pacote")

    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;sub/ok.txt;ok.txt"])
    manifesto_path = tmp_path / "manifesto.json"

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=manifesto_path, conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]


def test_tipos_de_anexo_ausente_e_acima_do_limite_nao_levam_o_nome_e_sao_diferentes(
    tmp_path, db_conn, lote_id, monkeypatch
):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    monkeypatch.setattr(arquivos_util, "MAX_BYTES_POR_ARQUIVO", 5)
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "Grande D'Avila.pdf").write_bytes(b"%PDF-1.4 conteudo acima do limite")

    linhas = ["AG1;Sumido D'Avila.pdf;Sumido D'Avila.pdf", "AG1;Grande D'Avila.pdf;Grande D'Avila.pdf"]
    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, linhas)
    _, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    erros = [o for o in ocorrencias if o.campo == "arquivo_origem"]
    assert len(erros) == 2
    assert all("Avila" in o.mensagem for o in erros)
    assert all("Avila" not in o.tipo for o in erros)
    assert erros[0].tipo != erros[1].tipo


def test_anexo_acima_do_limite_e_recusado_sem_ser_lido(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    monkeypatch.setattr(arquivos_util, "MAX_BYTES_POR_ARQUIVO", 5)
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "grande.pdf").write_bytes(b"%PDF-1.4 conteudo acima do limite")
    lidos = []
    ler_original = Path.read_bytes

    def _ler(caminho):
        lidos.append(caminho.name)
        return ler_original(caminho)

    monkeypatch.setattr(Path, "read_bytes", _ler)
    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, ["AG1;grande.pdf;grande.pdf"])

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert [o.tipo for o in ocorrencias] == ["Arquivo excede o limite de 20 MB"]
    assert "grande.pdf" not in lidos


def test_anexo_repetido_no_arquivo_entra_uma_vez_com_aviso(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")
    linhas = ["AG1;receita.txt;receita.txt", "AG1;receita.txt;receita.txt"]
    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, linhas)

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 1}
    assert [(o.severidade, o.linha, o.tipo) for o in ocorrencias] == [
        ("aviso", 3, "Anexo repetido no arquivo — linha ignorada")
    ]
    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 1


def test_anexo_repetido_com_outra_grafia_do_caminho_entra_uma_vez(tmp_path, db_conn, lote_id, monkeypatch):
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: tmp_path / "dados")
    _criar_agendamento_mapeado(db_conn, lote_id)
    pasta_anexos_pacote = tmp_path / "pacote_anexos"
    pasta_anexos_pacote.mkdir()
    (pasta_anexos_pacote / "receita.txt").write_bytes(b"conteudo legado")
    linhas = ["AG1;receita.txt;receita.txt", "AG1;./receita.txt;receita.txt"]
    caminho_csv = escrever_csv(tmp_path, "06.csv", _CABECALHO, linhas)

    contagens, ocorrencias = loader_agendamento_anexos.carregar(
        caminho_csv, pasta_anexos_pacote, lote_id, manifesto_path=tmp_path / "manifesto.json", conn=db_conn
    )

    assert contagens == {"inseridos": 1, "ignorados": 1}
    assert [(o.severidade, o.linha, o.tipo) for o in ocorrencias] == [
        ("aviso", 3, "Anexo repetido no arquivo — linha ignorada")
    ]
    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 1
