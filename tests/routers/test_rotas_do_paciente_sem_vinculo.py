import pytest
from fastapi.routing import iter_route_contexts

from app.dependencies import criar_cookie_sessao
from app.main import app
from app.repositories import pessoas as repo_pessoas
from tests.conftest import criar_usuario_com_papel

# Item 25.8 (F10-02): a lista sai das rotas do app; rota nova do paciente entra sozinha no teste.
_ROTAS = sorted(
    (metodo, rota.path)
    for rota in iter_route_contexts(app.routes)
    if hasattr(rota, "dependant") and "{paciente_id}" in rota.path
    for metodo in rota.methods
)
_SO_GESTAO = {("POST", "/pacientes/{paciente_id}/desativar"), ("POST", "/pacientes/{paciente_id}/reativar")}
_FORMULARIO = {"data_aquisicao": "2026-03-10", "grau": "pai"}


@pytest.fixture
def cenario(db_conn_com_dados, tmp_path):
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"%PDF-1.4 conteudo")
    pessoa_id = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Responsavel Teste')").lastrowid
    rel_id = repo_pessoas.adicionar_responsavel(1, pessoa_id, "mae", True, db_conn_com_dados)
    anexo_id = repo_pessoas.inserir_anexo_paciente(
        {
            "paciente_id": 1,
            "data_aquisicao": "2026-03-10",
            "criado_por": 1,
            "nome_arquivo_original": "doc.pdf",
            "nome_arquivo_armazenado": "doc.pdf",
            "caminho_arquivo": str(arquivo),
            "mime_type": "application/pdf",
            "tamanho_bytes": 17,
            "caminho_preview": None,
        },
        db_conn_com_dados,
    )
    db_conn_com_dados.commit()
    profissional = criar_usuario_com_papel(db_conn_com_dados, "profissional", "sem.vinculo@teste.com")
    return {"rel_id": rel_id, "anexo_id": anexo_id, "pessoa_id": pessoa_id, "profissional": profissional}


def _pedir(client, metodo, caminho, cenario):
    url = caminho.format(paciente_id=1, rel_id=cenario["rel_id"], anexo_id=cenario["anexo_id"])
    if metodo != "POST":
        return client.request(metodo, url, follow_redirects=False)
    arquivos = {"arquivos": ("novo.pdf", b"%PDF-1.4 novo", "application/pdf")}
    dados = {**_FORMULARIO, "pessoa_id": str(cenario["pessoa_id"])}
    return client.post(url, data=dados, files=arquivos, follow_redirects=False)


def test_ha_rotas_do_paciente_e_as_so_de_gestao_existem():
    assert len(_ROTAS) >= 20
    assert _SO_GESTAO <= set(_ROTAS)


@pytest.mark.parametrize(("metodo", "caminho"), _ROTAS, ids=[f"{m} {p}" for m, p in _ROTAS])
def test_profissional_sem_agendamento_com_o_paciente_nao_chega_ao_dado(client, cenario, metodo, caminho):
    client.cookies.set("qion_session", criar_cookie_sessao(cenario["profissional"]))
    esperado = 403 if (metodo, caminho) in _SO_GESTAO else 404
    assert _pedir(client, metodo, caminho, cenario).status_code == esperado

    # O mesmo pedido do administrador acha o paciente: o 404 acima vem da falta de vínculo, não de dado ausente.
    client.cookies.set("qion_session", criar_cookie_sessao(1))
    assert _pedir(client, metodo, caminho, cenario).status_code not in (403, 404)
