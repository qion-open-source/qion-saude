import sqlite3

import pytest

from app.database import _normalize_str
from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_agendamento_anexos, loader_paciente_anexos, orquestrador
from tests.conftest import _run_migrations_in_memory, senha_hash_teste


@pytest.fixture
def lote_id(db_conn):
    lote = repo_impl.criar_lote("dry_run", "hash-teste", db_conn)
    db_conn.commit()
    return lote


def escrever_csv(tmp_path, nome: str, cabecalho: str, linhas: list[str]):
    caminho = tmp_path / nome
    conteudo = cabecalho + "\n" + "\n".join(linhas)
    caminho.write_bytes(conteudo.encode("utf-8"))
    return caminho


@pytest.fixture
def conexao_arquivo(tmp_path, monkeypatch):
    """Conexão sqlite3 real (não em memória) — orquestrador.get_connection() e o
    backup físico precisam de um arquivo de verdade em disco."""
    db_path = tmp_path / "qion_teste.db"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("normalize", 1, _normalize_str)
    _run_migrations_in_memory(conn)
    conn.commit()

    senha_hash = senha_hash_teste()
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Profissional', '90909090909', 'prof@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'prof@t.com', ?)", (senha_hash,))
    conn.commit()

    def _get_connection():
        c = sqlite3.connect(str(db_path), check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA busy_timeout = 2000")
        c.create_function("normalize", 1, _normalize_str)
        return c

    pasta_dados = tmp_path / "qion_data"
    pasta_dados.mkdir()

    monkeypatch.setattr(orquestrador, "get_connection", _get_connection)
    monkeypatch.setattr(orquestrador, "caminho_banco", lambda: db_path)
    monkeypatch.setattr(orquestrador, "pasta_quion", lambda: pasta_dados)
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: pasta_dados)
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: pasta_dados)

    yield conn
    conn.close()


def escrever_pacote_valido(pasta, com_anexo=False, com_prontuario=False, com_documento=False, com_paciente_anexo=False):
    (pasta / "00_profissionais.csv").write_bytes(b"usuario_id_legado;usuario_id_qion\n1;1\n")
    (pasta / "01_pessoas.csv").write_bytes(
        b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
        b"1;11122233344;Fulano de Tal;1990-01-01;M;fulano@x.com;;;;;;;;\n"
    )
    (pasta / "02_pacientes.csv").write_bytes(b"id_legado;pessoa_id_legado;codigo_legado;observacoes\n1;1;COD-1;\n")
    (pasta / "03_servicos.csv").write_bytes(b"codigo;descricao\nCONS01;Consulta\n")
    (pasta / "04_agendamentos.csv").write_bytes(
        b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;operadora_id_legado\n"
        b"1;1;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;\n"
    )
    (pasta / "05_agendamento_servicos.csv").write_bytes(
        b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n1;CONS01;1;100.0\n"
    )
    (pasta / "09_operadoras.csv").write_bytes(b"id_legado;nome\n")

    if com_anexo:
        pasta_anexos = pasta / "anexos"
        pasta_anexos.mkdir(exist_ok=True)
        (pasta_anexos / "nota.txt").write_bytes(b"conteudo do anexo legado")
        (pasta / "06_agendamento_anexos.csv").write_bytes(
            b"agendamento_id_legado;arquivo_origem;nome_original\n1;nota.txt;nota.txt\n"
        )
    else:
        (pasta / "06_agendamento_anexos.csv").write_bytes(b"agendamento_id_legado;arquivo_origem;nome_original\n")

    if com_prontuario:
        (pasta / "07_prontuarios.csv").write_bytes(
            (
                "id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
                "1;1;1;<p>Evolução</p>;2020-01-01;10:00;11:00\n"
            ).encode()
        )
    else:
        (pasta / "07_prontuarios.csv").write_bytes(
            b"id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
        )

    if com_documento:
        (pasta / "08_documentos.csv").write_bytes(
            b"id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao\n"
            b"1;1;1;Atestado;atestado;<p>Texto</p>;2020-01-01 10:00:00\n"
        )
    else:
        (pasta / "08_documentos.csv").write_bytes(
            b"id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao\n"
        )

    if com_paciente_anexo:
        pasta_anexos = pasta / "anexos"
        pasta_anexos.mkdir(exist_ok=True)
        (pasta_anexos / "laudo.txt").write_bytes(b"conteudo do anexo de paciente legado")
        (pasta / "10_paciente_anexos.csv").write_bytes(
            b"paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original\n"
            b"1;1;2020-01-01;laudo.txt;laudo.txt\n"
        )
    else:
        (pasta / "10_paciente_anexos.csv").write_bytes(
            b"paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original\n"
        )
