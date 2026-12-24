import json

import pytest

from app.services.implantacao import orquestrador
from tests.services.implantacao.conftest import escrever_pacote_valido

_CABECALHO_PESSOAS = (
    b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
    b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
)
_CABECALHO_AGENDAMENTOS = (
    b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;"
    b"operadora_id_legado\n"
)


def _pacote_sem_cpf(pasta, **opcoes):
    pasta.mkdir()
    escrever_pacote_valido(pasta, **opcoes)
    (pasta / "01_pessoas.csv").write_bytes(_CABECALHO_PESSOAS + b"1;;Fulano Sem CPF;1990-01-01;M;;;;;;;;;\n")


def _com_segundo_agendamento(pasta):
    (pasta / "04_agendamentos.csv").write_bytes(
        _CABECALHO_AGENDAMENTOS
        + b"1;1;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;\n"
        + b"2;1;1;2020-02-01 10:00:00;2020-02-01 11:00:00;;concluido;\n"
    )
    (pasta / "05_agendamento_servicos.csv").write_bytes(
        b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n1;CONS01;1;100.0\n2;CONS01;1;100.0\n"
    )


def _importar(pasta, origem):
    assert orquestrador.executar_pipeline(pasta, executar=False, origem=origem) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True, origem=origem) == 0


def _contar(conn, tabela):
    return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


def _ultimo_resumo(conn):
    row = conn.execute("SELECT resumo_json FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["resumo_json"])


def test_nova_importacao_da_mesma_origem_pula_o_que_ja_entrou(tmp_path, conexao_arquivo):
    completo = {"com_anexo": True, "com_prontuario": True, "com_documento": True, "com_paciente_anexo": True}
    _pacote_sem_cpf(tmp_path / "p1", **completo)
    _importar(tmp_path / "p1", "Base A")
    _pacote_sem_cpf(tmp_path / "p2", **completo)
    _com_segundo_agendamento(tmp_path / "p2")

    _importar(tmp_path / "p2", "Base A")

    assert _contar(conexao_arquivo, "pessoas") == 2
    assert _contar(conexao_arquivo, "pacientes") == 1
    assert _contar(conexao_arquivo, "agendamentos") == 2
    assert _contar(conexao_arquivo, "agendamento_servicos") == 2
    assert _contar(conexao_arquivo, "agendamento_anexos") == 1
    assert _contar(conexao_arquivo, "prontuarios") == 1
    assert _contar(conexao_arquivo, "documentos") == 1
    assert _contar(conexao_arquivo, "paciente_anexos") == 1
    contagens = _ultimo_resumo(conexao_arquivo)["contagens"]
    assert contagens["pessoas"]["ja_importados"] == 1
    assert contagens["agendamentos"] == {
        "inseridos": 1,
        "ignorados": 0,
        "mensagens_enfileiradas": 0,
        "ja_importados": 1,
    }
    assert contagens["agendamento_servicos"] == {"inseridos": 1, "ignorados": 0, "ja_importados": 1}
    assert contagens["paciente_anexos"] == {"inseridos": 0, "ignorados": 0, "ja_importados": 1}


def test_outra_origem_nao_pula(tmp_path, conexao_arquivo):
    _pacote_sem_cpf(tmp_path / "p1")
    _importar(tmp_path / "p1", "Base A")
    _pacote_sem_cpf(tmp_path / "p2")
    _com_segundo_agendamento(tmp_path / "p2")

    _importar(tmp_path / "p2", "Base B")

    assert _contar(conexao_arquivo, "pessoas") == 3
    assert _contar(conexao_arquivo, "agendamentos") == 3
    assert [row["nome"] for row in conexao_arquivo.execute("SELECT nome FROM implantacao_origens ORDER BY id")] == [
        "Base A",
        "Base B",
    ]


@pytest.mark.parametrize("outra_grafia", ["IMPORTAÇÃO INICIAL", "importacao inicial"])
def test_outra_grafia_da_mesma_origem_pula_o_que_ja_entrou(tmp_path, conexao_arquivo, outra_grafia):
    _pacote_sem_cpf(tmp_path / "p1")
    _importar(tmp_path / "p1", "Importação inicial")
    _pacote_sem_cpf(tmp_path / "p2")
    _com_segundo_agendamento(tmp_path / "p2")

    _importar(tmp_path / "p2", outra_grafia)

    assert _contar(conexao_arquivo, "pessoas") == 2
    assert _contar(conexao_arquivo, "agendamentos") == 2
    assert [row["nome"] for row in conexao_arquivo.execute("SELECT nome FROM implantacao_origens")] == [
        "Importação inicial"
    ]


def test_registro_apagado_depois_nao_volta_e_a_linha_vira_aviso(tmp_path, conexao_arquivo):
    _pacote_sem_cpf(tmp_path / "p1")
    _importar(tmp_path / "p1", "Base A")
    agendamento_id = conexao_arquivo.execute("SELECT id FROM agendamentos").fetchone()["id"]
    conexao_arquivo.execute("DELETE FROM agendamento_servicos WHERE agendamento_id = ?", (agendamento_id,))
    conexao_arquivo.execute("DELETE FROM agendamentos WHERE id = ?", (agendamento_id,))
    conexao_arquivo.commit()
    _pacote_sem_cpf(tmp_path / "p2")
    _com_segundo_agendamento(tmp_path / "p2")

    _importar(tmp_path / "p2", "Base A")

    assert _contar(conexao_arquivo, "agendamentos") == 1
    assert _contar(conexao_arquivo, "agendamento_servicos") == 1
    lote_id = conexao_arquivo.execute("SELECT MAX(id) FROM implantacao_lotes").fetchone()[0]
    avisos = conexao_arquivo.execute(
        "SELECT entidade, linha, tipo FROM implantacao_ocorrencias WHERE lote_id = ? AND severidade = 'aviso'",
        (lote_id,),
    ).fetchall()
    assert [tuple(row) for row in avisos] == [
        ("agendamentos", 2, "id_legado: importado antes e apagado no QiON — linha pulada")
    ]


def test_pessoa_mesclada_leva_o_documento_novo_ao_cadastro_que_ficou(tmp_path, conexao_arquivo):
    _pacote_sem_cpf(tmp_path / "p1")
    _importar(tmp_path / "p1", "Base A")
    importada = conexao_arquivo.execute(
        "SELECT id_qion AS id FROM implantacao_chaves WHERE entidade = 'pessoas'"
    ).fetchone()
    cur = conexao_arquivo.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fulano Que Ficou')")
    conexao_arquivo.execute("UPDATE pessoas SET mesclada_em_id = ? WHERE id = ?", (cur.lastrowid, importada["id"]))
    conexao_arquivo.commit()
    _pacote_sem_cpf(tmp_path / "p2", com_documento=True)

    _importar(tmp_path / "p2", "Base A")

    documento = conexao_arquivo.execute("SELECT pessoa_id FROM documentos").fetchone()
    assert documento["pessoa_id"] == cur.lastrowid


def test_executar_com_origem_diferente_da_validacao_e_recusado(tmp_path, conexao_arquivo):
    _pacote_sem_cpf(tmp_path / "p1")
    assert orquestrador.executar_pipeline(tmp_path / "p1", executar=False, origem="Base A") == 0

    assert orquestrador.executar_pipeline(tmp_path / "p1", executar=True, origem="Base B") == 1

    assert _contar(conexao_arquivo, "agendamentos") == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM implantacao_lotes WHERE modo = 'executar'").fetchone()[0] == 0
