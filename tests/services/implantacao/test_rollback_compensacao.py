"""Critério de aceite 5 da spec: falha no meio do pipeline (após a cópia de
anexos) deixa banco e storage exatamente no estado anterior à execução."""

from app.services.implantacao import orquestrador
from tests.services.implantacao.conftest import escrever_pacote_valido


def test_falha_apos_copia_de_anexos_reverte_banco_e_storage(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_anexo=True, com_prontuario=True, com_documento=True)

    # Dry-run limpo primeiro, sem falha injetada — necessário para o gate de --executar.
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def _carregar_com_falha(*args, **kwargs):
        raise RuntimeError("falha injetada após a cópia de anexos (etapa 7 — prontuarios)")

    monkeypatch.setattr(orquestrador.loader_prontuarios, "carregar", _carregar_com_falha)

    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1

    # Banco: nenhuma das etapas 1-6 (já concluídas antes da falha, na mesma
    # transação) deve ter sobrevivido ao rollback. `pessoas` começa com 1
    # (o profissional pré-cadastrado pela fixture `conexao_arquivo`), as
    # demais tabelas começam vazias.
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == 1
    for tabela in ("pacientes", "agendamentos", "agendamento_servicos", "agendamento_anexos"):
        assert conexao_arquivo.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] == 0

    # Storage: o anexo fisicamente copiado durante a etapa 6 deve ter sido
    # removido pela compensação (manifesto), não deixado órfão em disco.
    anexos_dir = tmp_path / "qion_data" / "anexos"
    arquivos = [p for p in anexos_dir.rglob("*") if p.is_file()] if anexos_dir.is_dir() else []
    assert arquivos == []
    assert not list(tmp_path.glob("qion_data/implantacao_*.compensacao.json"))

    lote_falho = conexao_arquivo.execute(
        "SELECT status FROM implantacao_lotes WHERE modo='executar' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert lote_falho["status"] == "falhou"


def test_executar_apos_falha_permanece_possivel_com_pacote_corrigido(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_anexo=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    chamadas = {"n": 0}
    original = orquestrador.loader_agendamento_servicos.carregar

    def _falha_uma_vez(*args, **kwargs):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            raise RuntimeError("falha injetada")
        return original(*args, **kwargs)

    monkeypatch.setattr(orquestrador.loader_agendamento_servicos, "carregar", _falha_uma_vez)

    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0

    # Nova rodada de dry-run + executar sem a falha (pacote não mudou, mas o
    # ambiente/condição transitória que causou a falha não se repete) deve
    # voltar a funcionar normalmente — a falha anterior não deixa o pacote
    # "travado".
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
