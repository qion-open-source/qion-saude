import importlib
import io
import zipfile

from app.repositories import implantacao as repo_impl
from app.services.implantacao import orquestrador, parser
from tests.conftest import criar_usuario_com_papel
from tests.services.implantacao.conftest import escrever_pacote_valido


def _svc():
    return importlib.import_module("app.services.implantacao.descarte")


_CABECALHO_08 = "id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao"


def _erro(entidade, linha, campo="id_legado", tipo="Campo obrigatório ausente"):
    return {"entidade": entidade, "linha": linha, "severidade": "erro", "campo": campo, "tipo": tipo, "mensagem": tipo}


def _ocorrencias_do_ultimo_dry_run(conn):
    lote = conn.execute("SELECT id FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    return lote["id"], [dict(o) for o in repo_impl.listar_ocorrencias_por_lote(lote["id"], conn)]


def _pacote_com_paciente_repetido(pasta):
    escrever_pacote_valido(pasta, com_prontuario=True)
    (pasta / "02_pacientes.csv").write_bytes(
        b"id_legado;pessoa_id_legado;codigo_legado;observacoes\n1;1;COD-1;\n2;1;COD-2;\n"
    )
    (pasta / "04_agendamentos.csv").write_bytes(
        b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;"
        b"operadora_id_legado\n"
        b"1;1;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;\n"
        b"2;1;2;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;\n"
        b"3;1;99;2020-01-03 10:00:00;2020-01-03 11:00:00;;concluido;\n"
    )
    (pasta / "05_agendamento_servicos.csv").write_bytes(
        b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n1;CONS01;1;100.0\n2;CONS01;1;100.0\n"
    )
    (pasta / "07_prontuarios.csv").write_bytes(
        "id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
        "1;1;1;<p>Evolução</p>;2020-01-01;10:00;11:00\n"
        "2;2;2;<p>Evolução</p>;2020-01-02;10:00;11:00\n".encode()
    )


def test_planejar_separa_erro_proprio_de_cascata(tmp_path, conexao_arquivo):
    descarte = _svc()

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    _pacote_com_paciente_repetido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    _lote, ocorrencias = _ocorrencias_do_ultimo_dry_run(conexao_arquivo)

    plano = descarte.planejar(pasta, ocorrencias)

    assert plano.bloqueios == []
    assert [(item.arquivo, item.linha, item.motivo) for item in plano.linhas] == [
        ("02_pacientes.csv", 3, "erro"),
        ("04_agendamentos.csv", 3, "cascata"),
        ("04_agendamentos.csv", 4, "erro"),
        ("05_agendamento_servicos.csv", 3, "cascata"),
        ("07_prontuarios.csv", 3, "cascata"),
    ]
    assert plano.linhas[0].tipo.startswith("pessoa_id_legado repetido no arquivo")
    assert plano.linhas[0].cabecalho == "id_legado;pessoa_id_legado;codigo_legado;observacoes\n"
    assert plano.linhas[0].registro == "2;1;COD-2;\n"
    assert descarte.resumir(plano) == [
        {"arquivo": "Pacientes (02)", "erro": 1, "cascata": 0},
        {"arquivo": "Agendamentos (04)", "erro": 1, "cascata": 1},
        {"arquivo": "Serviços dos agendamentos (05)", "erro": 0, "cascata": 1},
        {"arquivo": "Prontuários (07)", "erro": 0, "cascata": 1},
    ]


def test_aplicar_tira_as_linhas_e_o_dry_run_seguinte_zera(tmp_path, conexao_arquivo):
    descarte = _svc()

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    _pacote_com_paciente_repetido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    _lote, ocorrencias = _ocorrencias_do_ultimo_dry_run(conexao_arquivo)
    originais = descarte.aplicar(pasta, descarte.planejar(pasta, ocorrencias))

    assert sorted(originais) == [
        "02_pacientes.csv",
        "04_agendamentos.csv",
        "05_agendamento_servicos.csv",
        "07_prontuarios.csv",
    ]
    assert (
        pasta / "02_pacientes.csv"
    ).read_bytes() == b"id_legado;pessoa_id_legado;codigo_legado;observacoes\n1;1;COD-1;\n"
    assert not list(pasta.glob("*.tmp"))
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM prontuarios").fetchone()[0] == 1


def test_aplicar_preserva_bytes_das_linhas_mantidas(tmp_path):
    descarte = _svc()

    linha_a = '1;1;1;Atestado;atestado;"<p>a\r\nb</p>";2020-01-01 10:00:00\r\n'
    linha_b = "2;1;1;Recibo;recibo;<p>x</p>;2020-01-02 10:00:00\r\n"
    linha_c = "3;1;1;Laudo;laudo;<p>y</p>;2020-01-03 10:00:00"
    conteudo = "﻿" + _CABECALHO_08 + "\r\n" + linha_a + "\r\n" + linha_b + linha_c
    (tmp_path / "08_documentos.csv").write_bytes(conteudo.encode("utf-8"))
    numeros = [numero for numero, _linha in parser.ler_csv(tmp_path / "08_documentos.csv", _CABECALHO_08.split(";"))]
    assert numeros == [2, 4, 5]

    plano = descarte.planejar(tmp_path, [_erro("documentos", 4, campo="titulo", tipo="Título inválido")])
    assert [(item.linha, item.registro) for item in plano.linhas] == [(4, linha_b)]
    originais = descarte.aplicar(tmp_path, plano)

    esperado = "﻿" + _CABECALHO_08 + "\r\n" + linha_a + "\r\n" + linha_c
    assert (tmp_path / "08_documentos.csv").read_bytes() == esperado.encode("utf-8")
    descarte.gravar(tmp_path, originais)
    assert (tmp_path / "08_documentos.csv").read_bytes() == conteudo.encode("utf-8")


def test_planejar_recusa_erro_de_estrutura_e_do_de_para(tmp_path):
    descarte = _svc()

    estrutura = _erro("pipeline", None, campo=None, tipo="Pacote inválido")
    sem_linha = _erro("pacientes", None)
    profissional = _erro("profissionais", 2, campo="usuario_id_qion", tipo="Usuário QiON inativo")

    plano = descarte.planejar(tmp_path, [estrutura, sem_linha, profissional])

    assert plano.linhas == []
    assert len(plano.bloqueios) == 2
    assert any("estrutura" in motivo for motivo in plano.bloqueios)
    assert any("DE-PARA" in motivo for motivo in plano.bloqueios)


def test_planejar_recusa_linha_que_nao_existe(tmp_path):
    descarte = _svc()

    (tmp_path / "08_documentos.csv").write_bytes((_CABECALHO_08 + "\n").encode())

    plano = descarte.planejar(tmp_path, [_erro("documentos", 2)])

    assert plano.linhas == []
    assert plano.bloqueios == ["08_documentos.csv: a linha 2 não existe no arquivo. Valide o pacote de novo."]


def test_planejar_ignora_aviso_e_info(tmp_path):
    descarte = _svc()

    aviso = {**_erro("documentos", 2), "severidade": "aviso"}

    plano = descarte.planejar(tmp_path, [aviso, {**aviso, "severidade": "info"}])

    assert plano.linhas == []
    assert plano.bloqueios == []


def _plano(descarte, motivo="erro"):
    return descarte.Plano(
        [descarte.LinhaDescartada("02_pacientes.csv", 3, motivo, "Tipo", "id_legado;x\n", "2;y\n")], []
    )


def test_registrar_grava_descarte_linhas_e_auditoria(db_conn):
    descarte = _svc()

    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "adm-descarte@t.com")
    lote_id = repo_impl.criar_lote("dry_run", "h1", db_conn)

    descarte_id = descarte.registrar(lote_id, ("h1", "h2"), "Fulana de Tal", usuario_id, _plano(descarte), db_conn)
    db_conn.commit()

    linha = db_conn.execute("SELECT * FROM implantacao_descartes WHERE id = ?", (descarte_id,)).fetchone()
    assert (linha["lote_id"], linha["pacote_hash_antes"], linha["pacote_hash_depois"]) == (lote_id, "h1", "h2")
    assert (linha["autorizado_por"], linha["usuario_id"]) == ("Fulana de Tal", usuario_id)
    assert (linha["linhas_erro"], linha["linhas_cascata"]) == (1, 0)
    assert repo_impl.listar_linhas_descartadas(descarte_id, db_conn) == [
        {
            "arquivo": "02_pacientes.csv",
            "linha": 3,
            "motivo": "erro",
            "tipo": "Tipo",
            "cabecalho": "id_legado;x\n",
            "registro": "2;y\n",
        }
    ]
    log = db_conn.execute(
        "SELECT usuario_id, acao, origem, dados_depois FROM log_auditoria WHERE entidade = 'implantacao_descartes'"
    ).fetchone()
    assert (log["usuario_id"], log["acao"], log["origem"]) == (usuario_id, "CREATE", "ui")
    assert "Fulana de Tal" in log["dados_depois"]
    assert "Pacientes (02): 1" in log["dados_depois"]


def test_listar_descartes_do_pacote_segue_a_cadeia_de_hashes(db_conn):
    descarte = _svc()

    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "adm-cadeia@t.com")
    lote_id = repo_impl.criar_lote("dry_run", "h1", db_conn)
    primeiro = descarte.registrar(lote_id, ("h1", "h2"), "Ana", usuario_id, _plano(descarte), db_conn)
    segundo = descarte.registrar(lote_id, ("h2", "h3"), "Bia", usuario_id, _plano(descarte, "cascata"), db_conn)
    descarte.registrar(lote_id, ("x1", "x2"), "Outra", usuario_id, _plano(descarte), db_conn)
    db_conn.commit()

    descartes = repo_impl.listar_descartes_do_pacote("h3", db_conn)

    assert [d["id"] for d in descartes] == [primeiro, segundo]
    assert [d["autorizado_por"] for d in descartes] == ["Ana", "Bia"]
    assert descartes[1]["linhas_cascata"] == 1
    assert descartes[0]["registrado_por"] == "Usuario administrador"
    assert repo_impl.listar_descartes_do_pacote("h1", db_conn) == []


def test_arquivo_linhas_devolve_zip_por_arquivo_e_motivos(tmp_path):
    descarte = _svc()

    linhas = [
        {
            "arquivo": "02_pacientes.csv",
            "linha": 3,
            "motivo": "erro",
            "tipo": "T1",
            "cabecalho": "a;b\r\n",
            "registro": "1;2\r\n",
        },
        {
            "arquivo": "02_pacientes.csv",
            "linha": 5,
            "motivo": "erro",
            "tipo": "T1",
            "cabecalho": "a;b\r\n",
            "registro": "3;4",
        },
        {
            "arquivo": "04_agendamentos.csv",
            "linha": 2,
            "motivo": "cascata",
            "tipo": "T2",
            "cabecalho": "c\n",
            "registro": "9\n",
        },
    ]

    with zipfile.ZipFile(io.BytesIO(descarte.arquivo_linhas(linhas))) as zf:
        assert zf.namelist() == ["02_pacientes.csv", "04_agendamentos.csv", "motivos.csv"]
        assert zf.read("02_pacientes.csv") == "﻿a;b\r\n1;2\r\n3;4\r\n".encode()
        assert zf.read("04_agendamentos.csv") == "﻿c\n9\n".encode()
        assert zf.read("motivos.csv").decode("utf-8").split("\r\n") == [
            "﻿arquivo;linha;motivo;tipo",
            "02_pacientes.csv;3;erro da própria linha;T1",
            "02_pacientes.csv;5;erro da própria linha;T1",
            "04_agendamentos.csv;2;depende de linha descartada;T2",
            "",
        ]
