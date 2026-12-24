import scripts.gerar_pacote_seed_faker as gerador
from app.services.implantacao import orquestrador


# Item 6.5: o guia do ambiente de teste manda gerar, conferir e gravar; formato mudado só de um lado falha aqui.
def test_pacote_ficticio_passa_na_conferencia_e_entra_inteiro(tmp_path, conexao_arquivo):
    pacote = tmp_path / "pacote"
    gerados = gerador.gerar_pacote(pacote, [1], 5, pct_agendamentos_futuros=5.0, teto_agendamentos_futuros=20, seed=42)

    assert orquestrador.executar_pipeline(pacote, executar=False) == 0
    assert orquestrador.executar_pipeline(pacote, executar=True) == 0

    def total(tabela):
        return conexao_arquivo.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]

    for tabela in ("pacientes", "agendamentos", "prontuarios", "documentos"):
        assert total(tabela) == gerados[tabela] > 0
    assert total("mensagem_fila") == 0
