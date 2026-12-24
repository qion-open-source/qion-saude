import json
import subprocess
from types import SimpleNamespace

import pytest

import scripts.check_claude_memory_pendencias as ccmp

_GATILHOS_POR_LABEL = dict(ccmp._GATILHOS)

# Item 17.34: o script chama o git e o gh; nos testes os dois são simulados (sem rede e sem o repositório real).
_RASTREADOS_SIMULADOS = ("scripts/check_conformance.py", "tests/conftest.py", "docs/so_no_indice_simulado.md")


def _run_simulado(args, **kwargs):
    if args[:2] == ["git", "ls-files"]:
        return subprocess.CompletedProcess(args, 0, stdout="\0".join(_RASTREADOS_SIMULADOS) + "\0")
    if args[:2] in (["git", "cat-file"], ["git", "merge-base"]):
        return subprocess.CompletedProcess(args, 0)
    if args[:3] == ["gh", "pr", "view"]:
        return subprocess.CompletedProcess(args, 0, stdout='{"state": "MERGED", "title": "PR simulada no teste"}\n')
    raise AssertionError(f"comando fora da simulação: {args}")


@pytest.fixture(autouse=True)
def _git_e_gh_simulados(monkeypatch):
    monkeypatch.setattr(ccmp, "subprocess", SimpleNamespace(run=_run_simulado))
    monkeypatch.setattr(ccmp, "shutil", SimpleNamespace(which=lambda nome: f"/simulado/{nome}"))
    ccmp._indice_rastreados.cache_clear()
    yield
    ccmp._indice_rastreados.cache_clear()


_CASOS_LITERAIS = [
    ("achado pendente", "Este arquivo registra um achado pendente para revisão futura."),
    ("pendente", "Este item ainda está pendente de decisão."),
    ("pr draft #", "Trabalho publicado como PR draft #7 nesta branch."),
    ("candidato a prompt futuro", "Fica como candidato a prompt futuro para o próximo ciclo."),
]


@pytest.mark.parametrize("label,texto", _CASOS_LITERAIS)
def test_regressao_frases_literais_ainda_detectadas(label, texto):
    regex = _GATILHOS_POR_LABEL[label]
    assert regex.search(ccmp._normalizar(texto))


def test_variante_acento_pendencia_detectada_pelo_gatilho_pendente():
    texto = "Pendência de decisão: este arquivo é candidato a arquivamento."
    regex = _GATILHOS_POR_LABEL["pendente"]
    assert regex.search(ccmp._normalizar(texto))


def test_variante_palavra_inserida_candidato_a_um_prompt_futuro_detectada():
    texto = "Fica como candidato a um prompt futuro, fora do escopo deste lote."
    regex = _GATILHOS_POR_LABEL["candidato a prompt futuro"]
    assert regex.search(ccmp._normalizar(texto))


def test_tres_ou_mais_palavras_inseridas_nao_e_detectado():
    texto = "Fica como candidato a um outro belo prompt futuro, fora do escopo."
    regex = _GATILHOS_POR_LABEL["candidato a prompt futuro"]
    assert not regex.search(ccmp._normalizar(texto))


def test_pendurado_nao_dispara_gatilho_pendente():
    texto = "O processo ficou pendurado aguardando resposta do serviço externo."
    regex = _GATILHOS_POR_LABEL["pendente"]
    assert not regex.search(ccmp._normalizar(texto))


def test_main_exit_0_e_resumo_conta_apenas_ocorrencias_validas(tmp_path, monkeypatch, capsys):
    conteudo = """---
name: exemplo
---

Publicado como PR draft #9 nesta branch.

Pendência de decisão sobre o item Y, ainda em aberto.

Fica como candidato a um prompt futuro, fora do escopo deste lote.

Fica como candidato a um outro belo prompt futuro, fora do escopo.

O processo ficou pendurado aguardando resposta do serviço externo.
"""
    (tmp_path / "exemplo.md").write_text(conteudo, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_MEMORY_DIR", str(tmp_path))

    resultado = ccmp.main()

    saida = capsys.readouterr().out
    assert resultado == 0
    assert "RESUMO: 3 ocorrência(s) de pendência encontrada(s), 0 com evidência" in saida


def _rodar_main(tmp_path, monkeypatch, capsys, paragrafo, extras=()):
    (tmp_path / "exemplo.md").write_text(f"---\nname: exemplo\n---\n\n{paragrafo}\n", encoding="utf-8")
    for nome in extras:
        (tmp_path / nome).write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_MEMORY_DIR", str(tmp_path))
    assert ccmp.main() == 0
    return capsys.readouterr().out


def test_uuid_do_origin_session_id_nao_vira_commit(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(
        tmp_path, monkeypatch, capsys, "Pendente. originSessionId: 0d3f1a2b-4c5d-4e6f-8a9b-0c1d2e3f4a5b"
    )
    assert "Commit " not in saida


def test_hash_solto_continua_conferido_como_commit(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: conferir o commit abcdef1.")
    assert "Commit abcdef1:" in saida


def test_nome_sem_caminho_rastreado_existe(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: rodar `check_conformance.py` de novo.")
    assert "Arquivo `check_conformance.py`: existe" in saida
    assert "0 com evidência" in saida


def test_nome_sem_caminho_da_pasta_de_memoria_existe(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(
        tmp_path,
        monkeypatch,
        capsys,
        "Pendente: ver `MEMORY.md` e `outra_nota.md`.",
        extras=("MEMORY.md", "outra_nota.md"),
    )
    assert "Arquivo `MEMORY.md`: existe" in saida
    assert "Arquivo `outra_nota.md`: existe" in saida
    assert "0 com evidência" in saida


def test_trecho_que_nao_e_arquivo_e_ignorado(tmp_path, monkeypatch, capsys):
    paragrafo = r"Pendente: `os.getenv`, `*.origins.qion.site`, `app.qion.site` e `C:\Dev\qion\app\main.py`."
    saida = _rodar_main(tmp_path, monkeypatch, capsys, paragrafo)
    assert "Arquivo " not in saida
    assert "0 com evidência" in saida


def test_arquivo_com_intervalo_de_linhas_e_conferido(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: ver `tests/conftest.py:142-145`.")
    assert "Arquivo `tests/conftest.py:142-145`: existe" in saida


def test_arquivo_que_sumiu_continua_desatualizado(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(
        tmp_path, monkeypatch, capsys, "Pendente: `scripts/nao_existe_item_1_49.py` e `nao_existe_item_1_49.py`."
    )
    assert "Arquivo `scripts/nao_existe_item_1_49.py`: não encontrado" in saida
    assert "Arquivo `nao_existe_item_1_49.py`: não encontrado" in saida
    assert "1 com evidência" in saida


def test_caminho_absoluto_de_servidor_e_ignorado(tmp_path, monkeypatch, capsys):
    paragrafo = "Pendente: conferir `/opt/qion/deploy/backup.sh` e `/var/log/qion-backup.log` no servidor."
    saida = _rodar_main(tmp_path, monkeypatch, capsys, paragrafo)
    assert "Arquivo " not in saida
    assert "0 com evidência" in saida


def test_referencia_a_outro_repositorio_irmao_e_ignorada(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ccmp, "_outros_repositorios", lambda: frozenset({"qion-operacao"}))
    paragrafo = "Pendente: `qion-operacao/docs/runbook_x.md` e `scripts/nao_existe_item_1_89.py`."
    saida = _rodar_main(tmp_path, monkeypatch, capsys, paragrafo)
    assert "Arquivo `qion-operacao/" not in saida
    assert "Arquivo `scripts/nao_existe_item_1_89.py`: não encontrado" in saida


def test_outros_repositorios_sao_as_pastas_irmas_com_git(tmp_path):
    (tmp_path / "qion" / ".git").mkdir(parents=True)
    (tmp_path / "qion-operacao" / ".git").mkdir(parents=True)
    (tmp_path / "qion-site").mkdir()
    (tmp_path / "qion-site" / ".git").write_text("gitdir: ../outro\n", encoding="utf-8")
    (tmp_path / "Claude outputs").mkdir()
    (tmp_path / "solto.md").write_text("x\n", encoding="utf-8")
    assert ccmp._outros_repositorios(tmp_path / "qion") == frozenset({"qion-operacao", "qion-site"})


_ESTADO = ".pendencias_estado.json"


def _rodada(tmp_path, monkeypatch, capsys, *paragrafos):
    corpo = "\n\n".join(paragrafos)
    (tmp_path / "exemplo.md").write_text(f"---\nname: exemplo\n---\n\n{corpo}\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_MEMORY_DIR", str(tmp_path))
    assert ccmp.main() == 0
    return capsys.readouterr().out


def test_primeira_rodada_grava_a_lista_na_pasta_de_memoria(tmp_path, monkeypatch, capsys):
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.", "Pendente: item B.")
    assert "ESTADO: sem lista anterior" in saida
    estado = json.loads((tmp_path / _ESTADO).read_text(encoding="utf-8"))
    assert sorted(o["trecho"] for o in estado["ocorrencias"].values()) == ["Pendente: item A.", "Pendente: item B."]


def test_segunda_rodada_mostra_as_novas_e_as_que_sumiram(tmp_path, monkeypatch, capsys):
    _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.", "Pendente: item B.")
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: item B.", "Pendente: item C.")
    assert "1 nova(s), 1 que sumiram." in saida
    assert 'Nova: exemplo.md — gatilho "pendente" — trecho: "Pendente: item C."' in saida
    assert 'Sumiu: exemplo.md — gatilho "pendente" — trecho: "Pendente: item A."' in saida
    assert saida.count("Nova: ") == 1
    assert saida.count("Sumiu: ") == 1


def test_rodada_sem_mudanca_nao_mostra_nova_nem_sumida(tmp_path, monkeypatch, capsys):
    _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.")
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.")
    assert "0 nova(s), 0 que sumiram." in saida
    assert "Nova: " not in saida
    assert "Sumiu: " not in saida


def test_lista_ilegivel_vira_aviso_e_e_regravada(tmp_path, monkeypatch, capsys):
    (tmp_path / _ESTADO).write_text("{", encoding="utf-8")
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.")
    assert "AVISO: lista anterior ilegível" in saida
    assert "ESTADO: sem lista anterior" in saida
    assert len(json.loads((tmp_path / _ESTADO).read_text(encoding="utf-8"))["ocorrencias"]) == 1


# Item 19.99: o bloco metadata: fica fora da chave e a nota de revisão conta como resolução.
_FRONTMATTER = "---\nname: exemplo\ndescription: item pendente\nmetadata:\n  type: project\n  modified: {}\n---"


def test_sem_metadata_tira_so_o_bloco_metadata():
    esperado = "---\nname: exemplo\ndescription: item pendente\n---"
    assert ccmp._sem_metadata(_FRONTMATTER.format("2026-11-29")) == esperado


def test_chave_nao_muda_quando_so_o_modified_muda():
    antes = ccmp._chave_ocorrencia("exemplo.md", "pendente", _FRONTMATTER.format("2026-11-01"))
    depois = ccmp._chave_ocorrencia("exemplo.md", "pendente", _FRONTMATTER.format("2026-11-29"))
    assert antes == depois


def _rodada_com_frontmatter(tmp_path, monkeypatch, capsys, modificado, *paragrafos):
    corpo = "\n\n".join(paragrafos)
    texto = f"{_FRONTMATTER.format(modificado)}\n\n{corpo}\n"
    (tmp_path / "exemplo.md").write_text(texto, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_MEMORY_DIR", str(tmp_path))
    assert ccmp.main() == 0
    return capsys.readouterr().out


def test_rodada_com_modified_novo_nao_mostra_nova_nem_sumida(tmp_path, monkeypatch, capsys):
    _rodada_com_frontmatter(tmp_path, monkeypatch, capsys, "2026-11-01", "Pendente: item A.")
    saida = _rodada_com_frontmatter(tmp_path, monkeypatch, capsys, "2026-11-29", "Pendente: item A.")
    assert "0 nova(s), 0 que sumiram." in saida


def test_nota_de_revisao_no_arquivo_tira_a_ocorrencia_do_a_revisar(tmp_path, monkeypatch, capsys):
    saida = _rodada(
        tmp_path,
        monkeypatch,
        capsys,
        "Pendente: `scripts/nao_existe_item_19_99.py`.",
        "**Revisão 2026-11-29:** o script saiu no item 19.99.",
    )
    assert "1 com evidência de estarem desatualizadas; 1 delas em arquivo com nota de revisão, 0 a revisar." in saida
    assert "exemplo.md (com nota de revisão):" in saida


def test_sem_nota_de_revisao_a_ocorrencia_continua_a_revisar(tmp_path, monkeypatch, capsys):
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: `scripts/nao_existe_item_19_99.py`.")
    assert "1 com evidência de estarem desatualizadas; 0 delas em arquivo com nota de revisão, 1 a revisar." in saida


@pytest.mark.parametrize(
    "nota",
    ["Revisão 2026-11-29: o script saiu.", "**Revisão:** o script saiu.", "Texto antes. **Revisão 2026-11-29:** saiu."],
)
def test_nota_fora_do_formato_nao_conta(tmp_path, monkeypatch, capsys, nota):
    saida = _rodada(tmp_path, monkeypatch, capsys, "Pendente: `scripts/nao_existe_item_19_99.py`.", nota)
    assert "0 delas em arquivo com nota de revisão, 1 a revisar." in saida


# Item 17.34: git e gh simulados pela fixture _git_e_gh_simulados (nenhum teste chama os de verdade).
def test_pr_conferida_pelo_gh_simulado(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: ver a PR #9.")
    assert 'PR #9: {"state": "MERGED", "title": "PR simulada no teste"}' in saida


def test_commit_conferido_pelo_git_simulado(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: conferir o commit abcdef1.")
    assert "Commit abcdef1: mesclado em main" in saida


def test_nome_rastreado_vem_do_indice_simulado(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendente: ver `so_no_indice_simulado.md`.")
    assert "Arquivo `so_no_indice_simulado.md`: existe" in saida


# Item 17.39: falsos alarmes da release v1.77.0 (trechos da memória copiados pelo Claude Code em 01/12/2026).
_FALSOS_ALARMES_V1_77_0 = {
    "frontmatter_fechadas": (
        "---\n"
        "name: project-release-v1-68-0\n"
        "description: Release v1.68.0 publicada e implantada nos 5 clientes em 2026-11-20 (a3d7173); pendências"
        ' B2/backup e nginx FECHADAS em 21/11/2026 (item 2.8 do painel "Backlog Achados de Uso")\n'
        "metadata:\n"
        "  node_type: memory\n"
        "  type: project\n"
        "  modified: 2026-11-20T23:41:55.224Z\n"
        "---\n"
    ),
    "nome_do_script_e_ja_fechadas": (
        "---\nname: exemplo\n---\n\n"
        "**How to apply:**\n"
        "- Revisão de memória (8.3) feita **antes** do commit. Achado: a memória dava como abertos o comentário"
        ' "Fase 6, futura" de `app/main.py` (corrigido em `a363f533`) e `project_lock_cleanup.md` (já não existe).\n'
        "- Avisos que seguem: falsos positivos do `check_claude_memory_pendencias.py`; tags v1.47.2/3 sem entrada"
        " no CHANGELOG (aceita).\n"
        "- Passo 14 (repositório público) não rodado. As pendências da [[project-release-v1-68-0]] (1º backup/B2,"
        " nginx) já estavam FECHADAS em 21/11/2026 (item 2.8 do painel).\n"
    ),
    "pr_draft_sem_numero": (
        "---\n"
        "name: project-revisao-memoria-pr-draft-mescladas\n"
        "description: \"Item 19.100 (revisão avulsa): 'PR draft #N' virou 'PR #N mesclada' no índice e nos"
        ' description: (40 trocas); PR #278 mesclada (2026-11-30, d2ad3810)"\n'
        "---\n"
    ),
    "script_de_pendencias": (
        "---\nname: exemplo\n---\n\n"
        "Itens 12.2, 17.27 e 19.99 (script de pendências: chave sem metadata:, nota de revisão conta como revisada)"
        " concluídos em 2026-11-30, PR #276 mesclada (2026-11-30, ead61b7c).\n"
    ),
}


def _rodar_texto(tmp_path, monkeypatch, capsys, texto, argv=None):
    (tmp_path / "exemplo.md").write_text(texto, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_MEMORY_DIR", str(tmp_path))
    assert (ccmp.main() if argv is None else ccmp.main(argv)) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("caso", sorted(_FALSOS_ALARMES_V1_77_0))
def test_falso_alarme_da_v1_77_0_nao_conta(tmp_path, monkeypatch, capsys, caso):
    saida = _rodar_texto(tmp_path, monkeypatch, capsys, _FALSOS_ALARMES_V1_77_0[caso])
    assert "RESUMO: 0 ocorrência(s)" in saida


def test_pendencia_em_aberto_da_v1_68_1_continua_a_revisar(tmp_path, monkeypatch, capsys):
    paragrafo = (
        "- Pendências em aberto no relatório: `project_lock_cleanup.md` candidato a exclusão; comentário"
        " desatualizado corrigido no commit `a363f533`."
    )
    saida = _rodar_main(tmp_path, monkeypatch, capsys, paragrafo)
    assert "RESUMO: 1 ocorrência(s)" in saida
    assert "1 a revisar." in saida


@pytest.mark.parametrize(
    "frase",
    [
        "Nada pendente neste item.",
        "Não há mais pendência de Origin CA.",
        "Nenhuma pendência neste arquivo.",
        "Sem pendências depois do merge.",
        "As pendências de B2 e disco foram fechadas em 21/11/2026.",
        "As duas pendências foram resolvidas.",
        "A pendência de merge abaixo é histórica.",
        "Rodar `check_claude_memory_pendencias.py` e ver `regras-pendentes.md` de novo.",
        "O script de pendências mudou no item 19.99.",
        "Ver o padrão 'PR draft #N' do item 19.100.",
    ],
)
def test_frase_que_nao_e_pendencia_nao_conta(tmp_path, monkeypatch, capsys, frase):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, frase)
    assert "RESUMO: 0 ocorrência(s)" in saida


def test_pendencia_real_ao_lado_de_uma_fechada_continua_contando(tmp_path, monkeypatch, capsys):
    saida = _rodar_main(tmp_path, monkeypatch, capsys, "Pendência de B2 fechada em 21/11. Falta a pendência do nginx.")
    assert "RESUMO: 1 ocorrência(s)" in saida


def test_sem_gravar_nao_cria_a_lista(tmp_path, monkeypatch, capsys):
    saida = _rodar_texto(tmp_path, monkeypatch, capsys, "---\nname: x\n---\n\nPendente: item A.\n", ["--sem-gravar"])
    assert "ESTADO: lista desta rodada não gravada (--sem-gravar)." in saida
    assert not (tmp_path / _ESTADO).exists()


def test_sem_gravar_compara_e_mantem_a_lista_anterior(tmp_path, monkeypatch, capsys):
    _rodada(tmp_path, monkeypatch, capsys, "Pendente: item A.")
    antes = (tmp_path / _ESTADO).read_bytes()
    saida = _rodar_texto(tmp_path, monkeypatch, capsys, "---\nname: x\n---\n\nPendente: item B.\n", ["--sem-gravar"])
    assert "1 nova(s), 1 que sumiram." in saida
    assert (tmp_path / _ESTADO).read_bytes() == antes


# Item 17.48: o gh escreve UTF-8; sem encoding, o Windows lê pela página de código local e quebra o acento.
def test_gh_pr_view_lido_em_utf8(monkeypatch):
    chamadas = []

    def _run_registra(args, **kwargs):
        chamadas.append(kwargs)
        return subprocess.CompletedProcess(args, 0, stdout='{"title": "comparação"}\n')

    monkeypatch.setattr(ccmp, "subprocess", SimpleNamespace(run=_run_registra))
    assert ccmp._verificar_pr("9") == '{"title": "comparação"}'
    assert chamadas[0].get("encoding") == "utf-8"
    assert chamadas[0].get("errors") == "replace"
