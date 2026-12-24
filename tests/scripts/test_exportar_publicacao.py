import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

_RAIZ = Path(__file__).parent.parent.parent
_SCRIPT = _RAIZ / "scripts" / "exportar_publicacao.py"

_EXCLUSOES = "# c\ndocs/archive/\ndocs/prompt_*.md\ndocs/clientes/\n"
_PERMITIDOS = "# p\ndocs/prompt_governanca_versao.md\n"


def _carregar():
    spec = importlib.util.spec_from_file_location("exportar_publicacao", _SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "core.autocrlf", "false")
    operacao = tmp_path / "operacao"
    (operacao / "publicacao").mkdir(parents=True)
    (operacao / "publicacao" / "padroes_proibidos.txt").write_text(
        "# p\nsegredo[ _-]?x\nnomeproibido\n", encoding="utf-8"
    )
    monkeypatch.setenv("QION_OPERACAO_DIR", str(operacao))
    (repo / "publicacao").mkdir()
    (repo / "publicacao" / "exclusoes.txt").write_text(_EXCLUSOES, encoding="utf-8")
    (repo / "publicacao" / "prompts_publicos.txt").write_text(_PERMITIDOS, encoding="utf-8")
    return tmp_path, repo, operacao


def _commitar(repo, arquivos):
    for nome, conteudo in arquivos.items():
        caminho = repo / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(conteudo if isinstance(conteudo, bytes) else conteudo.encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fixtura")


def _rodar(repo, destino, *extra):
    return _carregar().main(["--repo", str(repo), "--destino", str(destino), *extra])


def test_exclui_archive_clientes_e_prompts(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"docs/archive/a.md": "x", "docs/clientes/c.md": "x", "docs/prompt_x.md": "x", "app.py": "ok"})
    destino = tmp / "out"
    assert _rodar(repo, destino) == 0
    assert (destino / "app.py").exists()
    assert not (destino / "docs" / "archive").exists()
    assert not (destino / "docs" / "clientes").exists()
    assert not (destino / "docs" / "prompt_x.md").exists()


def test_prompt_permitido_entra(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"docs/prompt_governanca_versao.md": "x"})
    destino = tmp / "out"
    assert _rodar(repo, destino) == 0
    assert (destino / "docs" / "prompt_governanca_versao.md").exists()


def test_padrao_no_conteudo_sai_1_e_lista_linha_e_regra(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok\nlinha com SEGREDO_X aqui\n"})
    destino = tmp / "out"
    assert _rodar(repo, destino) == 1
    saida = capsys.readouterr().out
    assert "a.txt:2" in saida
    assert "regra 2" in saida
    assert "segredo" not in saida.lower().replace("segredo[", "")
    assert not destino.exists()


def test_padrao_no_nome_do_arquivo_sai_1(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"docs/nomeproibido.md": "limpo"})
    assert _rodar(repo, tmp / "out") == 1


def test_binario_so_confere_nome(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"img.bin": b"\0\0segredo x\0", "ok.txt": "ok"})
    assert _rodar(repo, tmp / "out") == 0


def test_padroes_ausente_ou_vazio_sai_2(ambiente):
    tmp, repo, operacao = ambiente
    _commitar(repo, {"a.txt": "ok"})
    arquivo = operacao / "publicacao" / "padroes_proibidos.txt"
    arquivo.write_text("# so comentario\n\n", encoding="utf-8")
    assert _rodar(repo, tmp / "out") == 2
    arquivo.unlink()
    assert _rodar(repo, tmp / "out") == 2
    assert not (tmp / "out").exists()


def test_arvore_suja_sai_2(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok"})
    (repo / "a.txt").write_text("alterado", encoding="utf-8")
    assert _rodar(repo, tmp / "out") == 2


def test_destino_nao_vazio_ou_dentro_do_repo_sai_2(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok"})
    ocupado = tmp / "ocupado"
    ocupado.mkdir()
    (ocupado / "x").write_text("x", encoding="utf-8")
    assert _rodar(repo, ocupado) == 2
    assert _rodar(repo, repo / "saida") == 2


def test_snapshot_limpo_tem_bytes_identicos_ao_blob(ambiente):
    tmp, repo, _ = ambiente
    conteudo = b"linha1\r\nlinha2\nfim"
    _commitar(repo, {"mix.txt": conteudo})
    destino = tmp / "out"
    assert _rodar(repo, destino) == 0
    assert (destino / "mix.txt").read_bytes() == conteudo
    assert not (destino / ".git").exists()


def test_referencia_a_excluido_gera_aviso_sem_mudar_saida(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"docs/guia.md": "ver docs/prompt_x.md e docs/archive/y.md\n", "docs/prompt_x.md": "x"})
    assert _rodar(repo, tmp / "out") == 0
    saida = capsys.readouterr().out
    assert "AVISO" in saida
    assert "docs/guia.md:1" in saida


def _verificar(repo, *extra):
    return _carregar().main(["--repo", str(repo), "--verificar", *extra])


def test_verificar_limpo_sai_0_sem_gravar_nada(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok"})
    antes = {p.name for p in tmp.iterdir()}
    assert _verificar(repo) == 0
    saida = capsys.readouterr().out
    assert any(ln.startswith("Verificados: ") and "Achados: 0" in ln for ln in saida.splitlines())
    assert {p.name for p in tmp.iterdir()} == antes


def test_verificar_com_achado_sai_1_e_lista_linha_e_regra(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok\nlinha com SEGREDO_X aqui\n"})
    antes = {p.name for p in tmp.iterdir()}
    assert _verificar(repo) == 1
    assert "ACHADO a.txt:2 regra 2" in capsys.readouterr().out
    assert {p.name for p in tmp.iterdir()} == antes


def test_verificar_confere_o_blob_do_ref_e_nao_o_disco(ambiente):
    _, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok"})
    (repo / "a.txt").write_text("SEGREDO_X", encoding="utf-8")
    assert _verificar(repo) == 0


def test_destino_e_verificar_sao_mutuamente_exclusivos_e_um_e_obrigatorio(ambiente):
    tmp, repo, _ = ambiente
    with pytest.raises(SystemExit) as junto:
        _carregar().main(["--repo", str(repo), "--verificar", "--destino", str(tmp / "out")])
    assert junto.value.code == 2
    with pytest.raises(SystemExit) as nenhum:
        _carregar().main(["--repo", str(repo)])
    assert nenhum.value.code == 2


def test_citacao_a_arquivo_inexistente_nao_gera_aviso(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"README.md": "ver docs/archive/nao_existe.md\n"})
    assert _rodar(repo, tmp / "out") == 0
    assert "AVISO" not in capsys.readouterr().out


def test_aviso_cita_prefixo_sem_ponto_final(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"docs/guia.md": "ver docs/archive/rel_360.\n", "docs/archive/rel_360_2026.md": "x"})
    assert _rodar(repo, tmp / "out") == 0
    saida = capsys.readouterr().out
    assert "AVISO docs/guia.md:1 cita docs/archive/rel_360\n" in saida


# Item 19.137: fora de docs/ e do CHANGELOG.md, citar documento excluído do snapshot reprova; dentro, é histórico.
def test_citacao_a_excluido_fora_de_docs_e_achado(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"app.py": "# ver docs/prompt_x.md\n", "docs/prompt_x.md": "x"})
    assert _rodar(repo, tmp / "out") == 1
    assert "ACHADO app.py:1 cita docs/prompt_x.md\n" in capsys.readouterr().out
    assert not (tmp / "out").exists()


def test_verificar_reprova_citacao_a_excluido_fora_de_docs(ambiente, capsys):
    _, repo, _ = ambiente
    _commitar(repo, {"scripts/x.py": "# docs/archive/y.md\n", "docs/archive/y.md": "x"})
    assert _verificar(repo) == 1
    assert "ACHADO scripts/x.py:1 cita docs/archive/y.md\n" in capsys.readouterr().out


def test_citacao_em_docs_e_no_changelog_segue_aviso(ambiente, capsys):
    _, repo, _ = ambiente
    citacao = "ver docs/archive/y.md\n"
    _commitar(repo, {"docs/guia.md": citacao, "CHANGELOG.md": citacao, "docs/archive/y.md": "x"})
    assert _verificar(repo) == 0
    saida = capsys.readouterr().out
    assert "AVISO docs/guia.md:1 cita docs/archive/y.md\n" in saida
    assert "AVISO CHANGELOG.md:1 cita docs/archive/y.md\n" in saida


# Item 19.158: a citação vem da lista de exclusões (documentos de docs/), não de um padrão fixo; a própria lista, o
# arquivo de dado fora de docs/ e o ponteiro com marcador não contam.
def test_citacao_segue_a_lista_de_exclusoes(ambiente, capsys):
    _, repo, _ = ambiente
    _commitar(
        repo,
        {
            "publicacao/exclusoes.txt": _EXCLUSOES + "docs/contrato.md\n.env.dev.enc\n",
            "docs/contrato.md": "x",
            ".env.dev.enc": "x",
            "deploy/x.py": "# ver docs/contrato.md\n",
            "scripts/y.py": "# ler .env.dev.enc e docs/clientes/<cliente>/roteiro.md\n",
            "docs/guia.md": "ver docs/contrato.md\n",
        },
    )
    assert _verificar(repo) == 1
    saida = capsys.readouterr().out
    assert "ACHADO deploy/x.py:1 cita docs/contrato.md\n" in saida
    assert "AVISO docs/guia.md:1 cita docs/contrato.md\n" in saida
    assert "publicacao/exclusoes.txt" not in saida
    assert "scripts/y.py" not in saida


# Item 19.137: no repositório, nenhum arquivo publicado fora de docs/ e do CHANGELOG.md cita documento excluído.
def test_repositorio_nao_cita_excluido_fora_de_docs():
    modulo = _carregar()
    incluidos, excluidos = modulo._separar(_RAIZ, "HEAD")
    padrao = modulo._regex_das_citacoes(modulo._ler_regras_do_ref(_RAIZ, "HEAD", "exclusoes.txt"))
    achados = []
    for arquivo in incluidos:
        caminho = _RAIZ / arquivo
        if not modulo._citacao_reprova(arquivo) or not caminho.is_file():
            continue
        dados = caminho.read_bytes()
        if b"\0" in dados:
            continue
        for n_linha, citado in modulo._citacoes_a_excluidos(
            arquivo, dados.decode("utf-8", "replace"), excluidos, padrao
        ):
            achados.append(f"{arquivo}:{n_linha} cita {citado}")
    assert achados == []


# Item 19.162: a citação é reconhecida quando, e só quando, a regra tira o arquivo do snapshot (_casa).
@pytest.mark.parametrize(
    "regra",
    ["docs/rel_*.md", "docs/rel_?.md", "docs/rel_[ab].md", "docs/rel_[!ab].md", "docs/rel_[a-c]*.md"],
)
@pytest.mark.parametrize(
    "nome",
    ["rel_a.md", "rel_c.md", "rel_a.b.md", "rel_ab-c.md", "rel_.md", "rel_a.txt", "sub/rel_a.md"],
)
def test_citacao_segue_a_mesma_regra_que_tira_o_arquivo(regra, nome):
    modulo = _carregar()
    caminho = f"docs/{nome}"
    achados = modulo._regex_das_citacoes([regra]).findall(f"ver {caminho}, no fim")
    assert (caminho in achados) == modulo._casa(caminho, regra)


# Item 19.162: no fnmatch, o [ sem par é o próprio sinal.
def test_colchete_sem_par_na_regra_vale_por_ele_mesmo():
    modulo = _carregar()
    padrao = modulo._regex_das_citacoes(["docs/rel_[a.md"])
    assert padrao.findall("ver docs/rel_[a.md e docs/rel_a.md") == ["docs/rel_[a.md"]


# Item 19.162: no repositório, o nome de todo documento excluído é reconhecido inteiro como citação.
def test_todo_documento_excluido_e_citavel():
    modulo = _carregar()
    _, excluidos = modulo._separar(_RAIZ, "HEAD")
    padrao = modulo._regex_das_citacoes(modulo._ler_regras_do_ref(_RAIZ, "HEAD", "exclusoes.txt"))
    assert [e for e in excluidos if e.startswith("docs/") and not padrao.fullmatch(e)] == []


def _clone_da_exportacao(tmp, repo):
    copia = tmp / "copia"
    assert _rodar(repo, copia) == 0
    _git(copia, "init", "-q")
    _git(copia, "config", "user.email", "t@example.com")
    _git(copia, "config", "user.name", "t")
    _git(copia, "config", "core.autocrlf", "false")
    _git(copia, "add", "-A")
    _git(copia, "commit", "-q", "-m", "copia")
    return copia


def test_conferir_copia_igual_sai_0(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"app.py": "ok", "docs/clientes/c.md": "x", "docs/prompt_governanca_versao.md": "x"})
    copia = _clone_da_exportacao(tmp, repo)
    capsys.readouterr()
    assert _carregar().conferir(repo, copia, "HEAD") == 0
    assert "Divergências: 0" in capsys.readouterr().out


def test_conferir_aponta_falta_sobra_e_conteudo(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"app.py": "ok", "b.txt": "b", "docs/clientes/c.md": "x"})
    copia = _clone_da_exportacao(tmp, repo)
    _git(copia, "rm", "-q", "app.py")
    (copia / "b.txt").write_text("alterado", encoding="utf-8")
    (copia / "docs" / "clientes").mkdir(parents=True)
    (copia / "docs" / "clientes" / "c.md").write_text("x", encoding="utf-8")
    _git(copia, "add", "-A")
    _git(copia, "commit", "-q", "-m", "divergente")
    capsys.readouterr()
    assert _carregar().conferir(repo, copia, "HEAD") == 1
    saida = capsys.readouterr().out
    assert "Divergências: 3" in saida
    assert "FALTA app.py" in saida
    assert "SOBRA docs/clientes/c.md" in saida
    assert "CONTEUDO b.txt" in saida


def test_conferir_aponta_executavel_que_perdeu_o_modo(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar(repo, {"run.sh": "echo ok\n"})
    (repo / "run.sh").chmod(0o755)
    _git(repo, "update-index", "--chmod=+x", "run.sh")
    _git(repo, "commit", "-q", "-m", "executavel")
    copia = _clone_da_exportacao(tmp, repo)
    _git(copia, "update-index", "--chmod=-x", "run.sh")
    _git(copia, "commit", "-q", "--allow-empty", "-m", "sem modo")
    capsys.readouterr()
    assert _carregar().conferir(repo, copia, "HEAD") == 1
    assert "MODO run.sh 100644 (esperado 100755)" in capsys.readouterr().out
    _git(copia, "update-index", "--chmod=+x", "run.sh")
    _git(copia, "commit", "-q", "-m", "modo")
    assert _carregar().conferir(repo, copia, "HEAD") == 0


def test_conferir_pela_linha_de_comando_e_clone_sem_commit_sai_2(ambiente):
    tmp, repo, _ = ambiente
    _commitar(repo, {"a.txt": "ok"})
    modulo = _carregar()
    copia = _clone_da_exportacao(tmp, repo)
    assert modulo.conferir(repo, copia, "HEAD") == 0
    assert modulo.main(["--repo", str(repo), "--conferir", str(copia)]) == 0
    vazio = tmp / "vazio"
    vazio.mkdir()
    _git(vazio, "init", "-q")
    assert modulo.main(["--repo", str(repo), "--conferir", str(vazio)]) == 2


def _commitar_executavel(repo):
    _commitar(repo, {"run.sh": "echo ok\n", "a.txt": "ok"})
    (repo / "run.sh").chmod(0o755)
    _git(repo, "update-index", "--chmod=+x", "run.sh")
    _git(repo, "commit", "-q", "-m", "executavel")


def test_executaveis_lista_os_arquivos_100755_do_ref(ambiente):
    _, repo, _ = ambiente
    _commitar_executavel(repo)
    assert _carregar()._executaveis(repo, "HEAD") == {"run.sh"}


@pytest.mark.skipif(sys.platform == "win32", reason="no Windows o disco não guarda o bit de execução")
def test_exportacao_grava_o_bit_de_execucao_e_a_copia_confere_sem_o_laco(ambiente, capsys):
    tmp, repo, _ = ambiente
    _commitar_executavel(repo)
    copia = _clone_da_exportacao(tmp, repo)
    assert (copia / "run.sh").stat().st_mode & 0o111
    assert not (copia / "a.txt").stat().st_mode & 0o111
    capsys.readouterr()
    assert _carregar().conferir(repo, copia, "HEAD") == 0
    assert "Divergências: 0" in capsys.readouterr().out
