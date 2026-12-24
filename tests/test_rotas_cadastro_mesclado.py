import inspect
import re
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

import app.dependencies as deps
from app.main import app

_LEVAM_AO_QUE_FICOU = {
    ("GET", "/pessoas/{pessoa_id}"),
    ("GET", "/pessoas/{pessoa_id}/editar"),
    ("GET", "/pessoas/{pessoa_id}/mesclar"),
    ("GET", "/pacientes/{paciente_id}"),
    ("GET", "/pacientes/{paciente_id}/editar"),
}


# O FastAPI guarda os routers incluídos fechados: percorrer app.routes direto não acharia nenhuma rota.
def _rotas_com(parametro: str) -> dict:
    return {
        (metodo, rota.path): [d.call for d in rota.dependant.dependencies]
        for rota in iter_route_contexts(app.routes)
        if parametro in (rota.path or "")
        for metodo in rota.methods
    }


def _sem_guarda(parametro: str, guarda) -> list:
    rotas = _rotas_com(parametro)
    esperadas_fora = {chave for chave in _LEVAM_AO_QUE_FICOU if parametro in chave[1]}
    assert esperadas_fora <= set(rotas)
    return sorted(chave for chave, chamadas in rotas.items() if guarda not in chamadas and chave not in esperadas_fora)


def test_rota_com_pessoa_id_recusa_pessoa_mesclada():
    assert _sem_guarda("{pessoa_id}", deps.recusar_pessoa_mesclada) == []


def test_rota_com_paciente_id_recusa_paciente_mesclado():
    assert _sem_guarda("{paciente_id}", deps.recusar_paciente_mesclado) == []


# Item 1.12: qualquer campo pessoa…_id ou paciente…_id (pessoa_a_id, pessoa_id_existente); ret_pessoa_id fica fora.
_ID_DE_CADASTRO = re.compile(r"(?:pessoa|paciente)(?:_[a-z0-9]+)*_id(?:_[a-z0-9]+)*")
_LE_CAMPO_DO_CORPO = re.compile(r"""\b(?:form|body|dados)\s*(?:\.get\(\s*|\[\s*)["']([a-z0-9_]+)["']""")
_REPASSA_O_CORPO = re.compile(r"dict\(form\)|form\.items\(\)|request\.json\(\)")
_RAIZ = Path(__file__).resolve().parents[1]
_NOVO = "tests/routers/test_recusa_cadastro_mesclado_no_corpo.py"

# Item 1.4 do painel Aprendizado Coevolutivo: rota de escrita que lê id de cadastro do corpo, ou repassa o corpo
# inteiro, aponta para o teste que prova a recusa do cadastro que saiu da mesclagem, ou diz por que não recebe id.
_PROVA_DA_RECUSA = {
    ("POST", "/atendimento/novo"): ("tests/services/test_atendimento.py", "test_agendar_paciente_mesclado_e_recusado"),
    ("POST", "/atendimento/{agendamento_id}/converter"): (
        "tests/services/test_atendimento.py",
        "test_converter_para_atendimento_recusa_mesclado",
    ),
    ("POST", "/documentos/novo"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_documento_novo_com_pessoa_mesclada_e_recusado",
    ),
    ("POST", "/documentos/{documento_id}/editar"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_editar_documento_recusa_pessoa_mesclada",
    ),
    ("POST", "/financeiro/transacoes/nova"): (
        "tests/services/test_financeiro.py",
        "test_lancamento_com_pessoa_mesclada_e_recusado",
    ),
    ("POST", "/financeiro/transacoes/{transacao_id}/editar"): (
        "tests/services/test_financeiro.py",
        "test_editar_lancamento_recusa_pessoa_mesclada",
    ),
    ("POST", "/financeiro/transacoes/recebimento-particular"): (
        "tests/services/test_financeiro.py",
        "test_recebimento_particular_recusa_mesclado",
    ),
    ("POST", "/identity/usuarios/convite"): (_NOVO, "test_convite_recusa_pessoa_mesclada"),
    ("POST", "/mensageria/chat/nova-mensagem"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_chat_nova_mensagem_recusa_pessoa_mesclada",
    ),
    ("POST", "/mensageria/chat/responder"): (
        "tests/routers/test_mensageria_chat.py",
        "test_chat_responder_com_cadastro_mesclado_e_recusado",
    ),
    ("POST", "/mensageria/chat/vincular-contato"): (
        "tests/routers/test_whatsapp_vincular_contato.py",
        "test_vincular_cadastro_mesclado_e_recusado",
    ),
    ("POST", "/mensageria/fila/nova"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_fila_nova_recusa_pessoa_mesclada",
    ),
    ("POST", "/mensageria/optin/conceder"): (
        "tests/routers/test_mensageria.py",
        "test_optin_conceder_com_pessoa_mesclada_e_recusado",
    ),
    ("POST", "/mensageria/optin/revogar"): (_NOVO, "test_optin_revogar_recusa_pessoa_mesclada"),
    ("POST", "/pacientes/novo"): (
        "tests/routers/test_pessoas_mesclagem.py",
        "test_paciente_novo_recusa_pessoa_mesclada",
    ),
    ("POST", "/pacientes/{paciente_id}/responsaveis"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_responsavel_recusa_pessoa_mesclada",
    ),
    ("POST", "/pessoas/duplicidades/nao-duplicidade"): (_NOVO, "test_nao_duplicidade_recusa_pessoa_mesclada"),
    ("POST", "/pessoas/{mantida_id}/mesclar/{absorvida_id}"): (
        "tests/services/test_pessoas_mesclagem.py",
        "test_bloqueia_cadastro_ja_mesclado",
    ),
    ("POST", "/whatsapp/fila"): (_NOVO, "test_whatsapp_fila_recusa_pessoa_mesclada"),
}

_NAO_RECEBE_ID_DE_CADASTRO = {
    ("POST", "/atendimento/{agendamento_id}/mover"): "o corpo só traz o novo horário",
    ("POST", "/financeiro/categorias/nova"): "sem pessoa; dict(form) só na volta com erro",
    ("POST", "/mensageria/chat/conversa"): "só abre a conversa (item 3.45); não grava cadastro",
    ("POST", "/mensageria/chat/nova-mensagem/abrir"): "só abre o formulário (item 3.45); o envio recusa",
    ("POST", "/financeiro/categorias/{categoria_id}/editar"): "sem pessoa; dict(form) só na volta com erro",
    ("POST", "/financeiro/operadoras/nova"): "sem pessoa; dict(form) só na volta com erro",
    ("POST", "/financeiro/operadoras/{operadora_id}/editar"): "sem pessoa; dict(form) só na volta com erro",
    ("POST", "/identity/pagamentos/credenciais/nova"): "pessoa jurídica do administrador (D20), sem id de pessoa",
    ("POST", "/pacientes/novo-inline"): "cria pessoa e paciente novos",
    ("POST", "/pacientes/{paciente_id}/editar"): "paciente pelo endereço, com recusar_paciente_mesclado",
    ("POST", "/pessoas-juridicas/nova"): "pessoa jurídica, sem id de pessoa no formulário",
    ("POST", "/pessoas-juridicas/{pj_id}/editar"): "pessoa jurídica, sem id de pessoa no formulário",
    ("POST", "/pessoas/novo"): "cria pessoa nova",
    ("POST", "/pessoas/novo-inline"): "cria pessoa nova",
    ("POST", "/pessoas/{pessoa_id}/editar"): "pessoa pelo endereço, com recusar_pessoa_mesclada",
    ("POST", "/whatsapp/optin/{pessoa_id}"): "pessoa pelo endereço, com recusar_pessoa_mesclada",
    ("POST", "/whatsapp/optout/{pessoa_id}"): "pessoa pelo endereço, com recusar_pessoa_mesclada",
}


def _rotas_com_id_no_corpo() -> set:
    achadas = set()
    for rota in iter_route_contexts(app.routes):
        metodos = (rota.methods or set()) & {"POST", "PUT", "PATCH", "DELETE"}
        if not metodos:
            continue
        fonte = inspect.getsource(rota.dependant.call)
        no_caminho = set(re.findall(r"\{(\w+)\}", rota.path))
        campos = {p.name for p in rota.dependant.body_params} | set(_LE_CAMPO_DO_CORPO.findall(fonte))
        lidos = {nome for nome in campos if _ID_DE_CADASTRO.fullmatch(nome)}
        if (lidos - no_caminho) or _REPASSA_O_CORPO.search(fonte):
            achadas |= {(metodo, rota.path) for metodo in metodos}
    return achadas


def test_rota_com_id_de_cadastro_no_corpo_esta_classificada():
    classificadas = set(_PROVA_DA_RECUSA) | set(_NAO_RECEBE_ID_DE_CADASTRO)
    assert not set(_PROVA_DA_RECUSA) & set(_NAO_RECEBE_ID_DE_CADASTRO)
    assert sorted(_rotas_com_id_no_corpo() ^ classificadas) == []


@pytest.mark.parametrize(("arquivo", "nome"), sorted(set(_PROVA_DA_RECUSA.values())))
def test_teste_que_prova_a_recusa_existe(arquivo, nome):
    caminho = _RAIZ / arquivo
    assert caminho.is_file(), arquivo
    assert re.search(rf"^(?:async )?def {nome}\(", caminho.read_text(encoding="utf-8"), re.M), f"{arquivo}::{nome}"
