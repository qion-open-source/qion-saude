import logging
import sqlite3

from app.repositories import agendamentos as repo_agendamentos
from app.services.implantacao import orquestrador
from tests.services.implantacao.conftest import escrever_pacote_valido

_VARREDURAS_PROIBIDAS = (["SCAN", "pe"], ["SCAN", "resp"], ["SCAN", "pe_prof"])


def _pacote_com_volume(pasta, quantidade):
    escrever_pacote_valido(pasta)
    cabecalho = (
        "id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        "cep;logradouro;numero;complemento;bairro;cidade;estado"
    )
    linhas = [f"{i};{10000000000 + i * 7};Pessoa {i};1990-01-01;M;;;;;;;;;" for i in range(1, quantidade + 1)]
    (pasta / "01_pessoas.csv").write_text(cabecalho + "\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    linhas = [f"{i};{i};COD-{i};" for i in range(1, quantidade + 1)]
    (pasta / "02_pacientes.csv").write_text(
        "id_legado;pessoa_id_legado;codigo_legado;observacoes\n" + "\n".join(linhas) + "\n", encoding="utf-8"
    )
    cabecalho = (
        "id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;"
        "observacoes;status;operadora_id_legado"
    )
    linhas = [f"{i};1;{i};2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;" for i in range(1, quantidade + 1)]
    (pasta / "04_agendamentos.csv").write_text(cabecalho + "\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    (pasta / "05_agendamento_servicos.csv").write_text(
        "agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n", encoding="utf-8"
    )


def _plano_da_lista_de_agendamentos(conn):
    comandos = []
    conn.set_trace_callback(comandos.append)
    repo_agendamentos.listar_paginado(None, None, [], None, None, 0, 5, conn)
    conn.set_trace_callback(None)
    consulta = [c for c in comandos if "FROM agendamentos ag" in c][-1]
    return [linha["detail"] for linha in conn.execute("EXPLAIN QUERY PLAN " + consulta)]


class _ConexaoQueFalha:
    def execute(self, sql, *args):
        raise sqlite3.OperationalError("database is locked")

    def commit(self):
        raise AssertionError("commit sem ANALYZE")


def test_executar_reanalisa_o_banco_e_a_lista_busca_pela_chave(tmp_path, conexao_arquivo):
    # Estatística gravada com o banco quase vazio, como a do ANALYZE semanal antes da importação.
    conexao_arquivo.execute("ANALYZE")
    conexao_arquivo.commit()
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    _pacote_com_volume(pasta, 300)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    estatistica = conexao_arquivo.execute(
        "SELECT stat FROM sqlite_stat1 WHERE idx = 'sqlite_autoindex_pessoas_1'"
    ).fetchone()["stat"]
    assert estatistica.split()[0] == "301"
    # O planejador carrega a estatística ao abrir a conexão, como cada pedido da aplicação.
    conexao_nova = orquestrador.get_connection()
    try:
        plano = _plano_da_lista_de_agendamentos(conexao_nova)
    finally:
        conexao_nova.close()
    assert [passo for passo in plano if passo.split()[:2] in _VARREDURAS_PROIBIDAS] == []


def test_falha_no_analyze_so_avisa_no_log(caplog):
    with caplog.at_level(logging.WARNING, logger="app.services.implantacao.orquestrador"):
        orquestrador._reanalisar_banco(_ConexaoQueFalha())

    assert "ANALYZE depois da importação falhou" in caplog.text
