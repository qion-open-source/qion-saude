import ast
import inspect
import re
import sys
import textwrap
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

from app.main import app

_RAIZ = Path(__file__).resolve().parents[1]

# Item 1.3 do painel Aprendizado Coevolutivo: rota de escrita que reabre uma tela com erro aponta para o teste que
# prova a volta com o que foi enviado (especificacao_crud_lista_gerenciavel.md §4.5) ou diz por que não devolve campo.
_PROVA_DA_VOLTA = {
    ("POST", "/atendimento/novo"): (
        "tests/routers/test_atendimento.py",
        "test_post_novo_erro_mantem_servicos_marcados",
    ),
    ("POST", "/atendimento/{agendamento_id}/editar"): (
        "tests/routers/test_atendimento.py",
        "test_post_editar_com_erro_devolve_os_servicos_marcados",
    ),
    ("POST", "/atendimento/{agendamento_id}/servicos"): (
        "tests/routers/test_atendimento.py",
        "test_incluir_servico_com_erro_devolve_o_enviado",
    ),
    ("POST", "/atendimento/{agendamento_id}/servicos/{rel_id}/editar"): (
        "tests/routers/test_atendimento.py",
        "test_editar_servico_do_agendamento_com_erro_devolve_o_enviado",
    ),
    ("POST", "/calendario/novo"): ("tests/routers/test_calendario.py", "test_criar_evento_erro_reexibe_o_digitado"),
    ("POST", "/calendario/{evento_id}/editar"): (
        "tests/routers/test_calendario.py",
        "test_editar_evento_erro_reexibe_o_digitado",
    ),
    ("POST", "/documentos/modelos/novo"): (
        "tests/routers/test_documentos.py",
        "test_post_novo_modelo_erro_reexibe_o_digitado_doc",
    ),
    ("POST", "/documentos/modelos/{modelo_id}/editar"): (
        "tests/routers/test_documentos.py",
        "test_post_editar_modelo_erro_reexibe_o_digitado_doc",
    ),
    ("POST", "/documentos/novo"): (
        "tests/routers/test_busca_escolha_servidor.py",
        "test_documento_novo_recusado_mantem_pessoa_e_profissional",
    ),
    ("POST", "/documentos/{documento_id}/editar"): (
        "tests/routers/test_documentos.py",
        "test_editar_documento_erro_reexibe_o_digitado",
    ),
    ("POST", "/financeiro/transacoes/{transacao_id}/cobranca-whatsapp"): (
        "tests/routers/test_financeiro.py",
        "test_cobranca_recusada_devolve_o_emissor_escolhido",
    ),
    ("POST", "/financeiro/categorias/nova"): (
        "tests/routers/test_financeiro.py",
        "test_post_nova_categoria_erro_devolve_nome_e_tipo",
    ),
    ("POST", "/financeiro/categorias/{categoria_id}/editar"): (
        "tests/routers/test_financeiro.py",
        "test_post_editar_categoria_erro_devolve_o_nome_limpo",
    ),
    ("POST", "/financeiro/lotes/novo"): (
        "tests/routers/test_financeiro.py",
        "test_lote_com_erro_devolve_o_enviado_e_so_os_marcados",
    ),
    ("POST", "/financeiro/operadoras/nova"): (
        "tests/routers/test_financeiro.py",
        "test_post_nova_operadora_erro_devolve_o_nome",
    ),
    ("POST", "/financeiro/operadoras/{operadora_id}/editar"): (
        "tests/routers/test_financeiro.py",
        "test_operadoras_post_editar_nome_limpo_volta_vazio",
    ),
    ("POST", "/financeiro/transacoes/nova"): (
        "tests/routers/test_financeiro.py",
        "test_transacoes_post_nova_erro_devolve_o_enviado",
    ),
    ("POST", "/financeiro/transacoes/{transacao_id}/baixa"): (
        "tests/routers/test_financeiro.py",
        "test_baixa_com_erro_devolve_a_data_enviada",
    ),
    ("POST", "/financeiro/transacoes/{transacao_id}/editar"): (
        "tests/routers/test_financeiro.py",
        "test_transacoes_post_editar_erro_mantem_categoria_com_nome",
    ),
    ("POST", "/identity/aceitar-convite/{token}"): (
        "tests/routers/test_identity_usuarios.py",
        "test_aceitar_convite_com_erro_devolve_o_enviado",
    ),
    ("POST", "/identity/certificado/importar"): (
        "tests/routers/test_identity_certificado.py",
        "test_importar_com_erro_devolve_o_nome_amigavel",
    ),
    ("POST", "/identity/configuracoes/email"): (
        "tests/routers/test_email_config.py",
        "test_post_config_com_erro_devolve_o_enviado",
    ),
    ("POST", "/identity/configuracoes/identidade"): (
        "tests/routers/test_configuracoes_identidade.py",
        "test_nome_invalido_volta_com_o_digitado",
    ),
    ("POST", "/identity/configuracoes/perfil"): (
        "tests/routers/test_identity.py",
        "test_post_perfil_erro_reexibe_o_digitado",
    ),
    ("POST", "/identity/configuracoes/whatsapp"): (
        "tests/routers/test_whatsapp_config.py",
        "test_post_config_com_erro_devolve_o_enviado",
    ),
    ("POST", "/identity/horarios"): ("tests/routers/test_identity.py", "test_horarios_com_erro_devolve_o_enviado"),
    ("POST", "/identity/login"): ("tests/routers/test_identity.py", "test_login_com_erro_devolve_o_email_e_a_caixa"),
    ("POST", "/identity/recuperar-senha/confirmar"): (
        "tests/routers/test_identity.py",
        "test_recuperar_senha_confirmar_com_erro_devolve_o_email",
    ),
    ("POST", "/identity/setup"): ("tests/routers/test_identity_setup.py", "test_post_setup_com_erro_devolve_o_enviado"),
    ("POST", "/identity/pagamentos/credenciais/nova"): (
        "tests/routers/test_pagamentos_cadastro.py",
        "test_credencial_recusada_volta_com_as_escolhas_e_sem_a_chave",
    ),
    ("POST", "/identity/pagamentos/empresas/nova"): (
        "tests/routers/test_pagamentos_cadastro.py",
        "test_empresa_invalida_volta_ao_formulario_com_o_motivo_e_o_que_foi_digitado",
    ),
    ("POST", "/identity/pagamentos/empresas/{empresa_id}/editar"): (
        "tests/routers/test_pagamentos_cadastro.py",
        "test_editar_empresa_com_erro_devolve_o_digitado",
    ),
    ("POST", "/identity/usuarios/convite"): (
        "tests/routers/test_identity_usuarios.py",
        "test_post_convite_com_busca_que_nao_confere_nao_grava",
    ),
    ("POST", "/identity/usuarios/{usuario_id}/profissional"): (
        "tests/routers/test_identity_usuarios.py",
        "test_post_profissional_terceiro_campo_ausente_retorna_422_preserva_valores",
    ),
    ("POST", "/implantacao/pacotes/{uuid}/mapeamento"): (
        "tests/routers/test_implantacao.py",
        "test_confirmar_mapeamento_usuario_nao_selecionado_volta_a_tela_com_as_escolhas",
    ),
    ("POST", "/mensageria/chat/nova-mensagem"): (
        "tests/routers/test_mensageria.py",
        "test_chat_nova_mensagem_com_erro_devolve_o_texto_da_mensagem",
    ),
    ("POST", "/mensageria/chat/salvar-contato"): (
        "tests/routers/test_whatsapp_salvar_contato.py",
        "test_salvar_contato_com_erro_devolve_o_nome_digitado",
    ),
    ("POST", "/mensageria/fila/nova"): (
        "tests/routers/test_mensageria.py",
        "test_fila_nova_com_erro_devolve_o_corpo_e_a_data",
    ),
    ("POST", "/mensageria/fila/{id}/editar"): (
        "tests/routers/test_mensageria.py",
        "test_fila_editar_com_erro_devolve_a_data_enviada",
    ),
    ("POST", "/pacientes/novo"): (
        "tests/routers/test_pacientes.py",
        "test_novo_paciente_para_pessoa_ja_paciente_devolve_o_enviado",
    ),
    ("POST", "/pacientes/{paciente_id}/editar"): (
        "tests/routers/test_pacientes.py",
        "test_editar_paciente_erro_reexibe_o_digitado",
    ),
    ("POST", "/pacientes/{paciente_id}/responsaveis"): (
        "tests/routers/test_pacientes.py",
        "test_adicionar_responsavel_com_erro_devolve_o_enviado",
    ),
    ("POST", "/pessoas-juridicas/nova"): (
        "tests/routers/test_pessoas_juridicas.py",
        "test_post_nova_pj_com_erro_devolve_o_enviado",
    ),
    ("POST", "/pessoas-juridicas/{pj_id}/editar"): (
        "tests/routers/test_pessoas_juridicas.py",
        "test_editar_pj_campo_limpo_volta_vazio",
    ),
    ("POST", "/pessoas/novo"): (
        "tests/routers/test_pessoas_duplicidade_aviso.py",
        "test_novo_pessoa_com_candidata_forte_volta_422_sem_gravar",
    ),
    ("POST", "/pessoas/{mantida_id}/mesclar/{absorvida_id}"): (
        "tests/routers/test_pessoas_mesclagem.py",
        "test_envio_sem_confirmacao_nao_muda_nada",
    ),
    ("POST", "/pessoas/{pessoa_id}/editar"): (
        "tests/routers/test_pessoas.py",
        "test_editar_pessoa_erro_reexibe_o_digitado",
    ),
    ("POST", "/pops/"): ("tests/routers/test_pops.py", "test_post_novo_pop_com_erro_devolve_o_enviado"),
    ("POST", "/pops/categorias/"): (
        "tests/routers/test_pops.py",
        "test_post_nova_categoria_com_erro_devolve_o_enviado",
    ),
    ("POST", "/pops/categorias/{categoria_id}"): (
        "tests/routers/test_pops.py",
        "test_post_editar_categoria_com_erro_devolve_a_descricao_limpa",
    ),
    ("POST", "/pops/{modelo_id}"): ("tests/routers/test_pops.py", "test_post_editar_pop_com_erro_devolve_o_enviado"),
    ("POST", "/profissional/"): (
        "tests/routers/test_profissional.py",
        "test_post_profissional_especialidade_ausente_retorna_422_preserva_valores",
    ),
    ("POST", "/prontuarios/modelos/novo"): (
        "tests/routers/test_prontuarios.py",
        "test_post_novo_modelo_erro_reexibe_o_digitado_ficha",
    ),
    ("POST", "/prontuarios/modelos/{modelo_id}/editar"): (
        "tests/routers/test_prontuarios.py",
        "test_post_editar_modelo_erro_reexibe_o_digitado_ficha",
    ),
    ("POST", "/servicos/novo"): ("tests/routers/test_servicos.py", "test_criar_servico_valor_negativo_422_com_eco"),
    ("POST", "/servicos/{servico_id}/editar"): (
        "tests/routers/test_servicos.py",
        "test_editar_servico_erro_reexibe_o_digitado",
    ),
}

_SEM_CAMPOS_A_DEVOLVER = {
    ("POST", "/atendimento/{agendamento_id}/anexos"): "só arquivo; parcial só de erro",
    ("POST", "/atendimento/{agendamento_id}/optin-conceder"): "só botão; parcial só de erro",
    ("POST", "/financeiro/transacoes/{transacao_id}/cancelar"): "detalhe com mensagem; o modal não volta",
    ("POST", "/financeiro/transacoes/{transacao_id}/estorno"): "só botão; detalhe com mensagem",
    ("POST", "/financeiro/transacoes/{transacao_id}/limpar-cobranca"): "só botão; detalhe com mensagem",
    ("POST", "/identity/alterar-senha"): "só senha",
    ("POST", "/identity/certificado/importar-a3"): "importação A3 desativada; não recebe campo",
    ("POST", "/identity/configuracoes/email/teste"): "só botão; o formulário mostra o gravado",
    ("POST", "/identity/configuracoes/identidade/imagens"): "só arquivo; prévia e botões não têm campo",
    ("POST", "/identity/configuracoes/importacao"): "só o liga/desliga oculto do botão",
    ("POST", "/identity/configuracoes/perfil/logomarca"): "só arquivo",
    ("POST", "/identity/pagamentos/credenciais/{credencial_id}/ativar"): "só botão; lista com mensagem",
    ("POST", "/identity/pagamentos/credenciais/{credencial_id}/chave"): "só a chave, que nunca volta para a tela",
    ("POST", "/identity/pagamentos/credenciais/{credencial_id}/desativar"): "só botão; lista com mensagem",
    ("POST", "/identity/redefinir-senha"): "só senha",
    ("POST", "/identity/usuarios/{usuario_id}/transferir-administrador"): "confirmação sem campos",
    ("POST", "/identity/usuarios/{usuario_id}/trocar-papel"): "só o papel oculto do botão",
    ("POST", "/mensageria/chat/nova-mensagem/abrir"): "só abre o modal",
    ("POST", "/mensageria/chat/salvar-contato/abrir"): "só abre o modal",
    ("POST", "/mensageria/chat/vincular-contato"): "a escolha é um clique no resultado; nada preenchido no envio",
    ("POST", "/mensageria/chat/vincular-contato/abrir"): "só abre o modal",
    ("POST", "/pacientes/{paciente_id}/anexos"): "parcial só de erro; o formulário não é trocado",
    ("POST", "/pacientes/{paciente_id}/anexos/{anexo_id}/editar-data"): "parcial só de erro; a linha não é trocada",
    ("POST", "/pessoas-juridicas/{pj_id}/excluir"): "só botão; detalhe com mensagem",
    ("POST", "/pessoas-juridicas/{pj_id}/logomarca"): "só arquivo",
    ("POST", "/pessoas/{pessoa_id}/optin"): "só botão; widget sem campo preenchível",
    ("POST", "/pessoas/{pessoa_id}/optout"): "só botão; widget sem campo preenchível",
    ("POST", "/profissional/assinatura"): "só arquivo",
}


def _reabre_com_erro(fonte: str) -> bool:
    nos = list(ast.walk(ast.parse(textwrap.dedent(fonte))))
    respostas = [n for n in nos if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "TemplateResponse"]
    for no in respostas:
        status = next((k.value for k in no.keywords if k.arg == "status_code"), None)
        if status is not None and not (isinstance(status, ast.Constant) and status.value == 200):
            return True
        contexto = no.args[2] if len(no.args) > 2 else None
        if isinstance(contexto, ast.Dict) and any(
            isinstance(chave, ast.Constant) and str(chave.value).startswith("erro") for chave in contexto.keys
        ):
            return True
    # O contexto pode receber o erro antes da resposta (contexto["erro"] = ...), com status 200.
    return bool(respostas) and any(
        isinstance(no, ast.Subscript)
        and isinstance(no.ctx, ast.Store)
        and isinstance(no.slice, ast.Constant)
        and str(no.slice.value).startswith("erro")
        for no in nos
    )


# A rota pode montar a tela de erro numa função do próprio router: olha também as que ela chama pelo nome.
def _fontes(funcao) -> list:
    fonte = inspect.getsource(funcao)
    modulo = sys.modules[funcao.__module__]
    fontes = [fonte]
    for no in ast.walk(ast.parse(textwrap.dedent(fonte))):
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
            ajudante = getattr(modulo, no.func.id, None)
            if inspect.isfunction(ajudante) and ajudante.__module__ == modulo.__name__:
                fontes.append(inspect.getsource(ajudante))
    return fontes


def _rotas_que_reabrem_com_erro() -> set:
    achadas = set()
    for rota in iter_route_contexts(app.routes):
        metodos = (rota.methods or set()) & {"POST", "PUT", "PATCH", "DELETE"}
        if metodos and any(_reabre_com_erro(fonte) for fonte in _fontes(rota.dependant.call)):
            achadas |= {(metodo, rota.path) for metodo in metodos}
    return achadas


def test_descoberta_ve_tela_de_erro_montada_na_rota_e_em_funcao_do_router():
    achadas = _rotas_que_reabrem_com_erro()
    assert ("POST", "/atendimento/{agendamento_id}/editar") in achadas
    assert ("POST", "/mensageria/chat/nova-mensagem/abrir") in achadas
    assert ("POST", "/mensageria/chat/vincular-contato") in achadas
    assert ("POST", "/pessoas/duplicidades/nao-duplicidade") not in achadas


def test_rota_que_reabre_tela_com_erro_esta_classificada():
    classificadas = set(_PROVA_DA_VOLTA) | set(_SEM_CAMPOS_A_DEVOLVER)
    assert not set(_PROVA_DA_VOLTA) & set(_SEM_CAMPOS_A_DEVOLVER)
    assert sorted(_rotas_que_reabrem_com_erro() ^ classificadas) == []


@pytest.mark.parametrize(("arquivo", "nome"), sorted(set(_PROVA_DA_VOLTA.values())))
def test_teste_que_prova_a_volta_existe(arquivo, nome):
    caminho = _RAIZ / arquivo
    assert caminho.is_file(), arquivo
    assert re.search(rf"^(?:async )?def {nome}\(", caminho.read_text(encoding="utf-8"), re.M), f"{arquivo}::{nome}"


# Item 1.115 do painel Achados de Uso: a volta com erro monta a tela com as chaves da abertura da mesma tela.
_SO_NA_VOLTA = {"erro", "erro_teste", "erro_assinatura", "dados"}
_RET_PJ = {"ret_page", "ret_page_size", "ret_q", "ret_source"}
_VOLTA_SEM_CHAVE_DA_ABERTURA = {
    ("atendimento.py", "servico_atualizar_valor"): ({"valor_unitario"}, "a tela usa valor_enviado na volta"),
    ("identity.py", "get_aceitar_convite"): ({"convite", "token"}, "convite inválido: a tela só mostra o aviso"),
    ("identity.py", "post_aceitar_convite"): ({"convite", "token"}, "convite inválido: a tela só mostra o aviso"),
    ("identity.py", "post_horarios"): ({"pendencia"}, "o aviso vem da agenda pela URL; o envio não o leva"),
    ("pacientes.py", "post_novo"): ({"pessoa_presel"}, "cadastro novo, ou busca que não confere (item 1.93)"),
    ("pessoas_juridicas.py", "post_excluir"): (_RET_PJ, "os formulários do detalhe não levam o retorno"),
    ("pessoas_juridicas.py", "post_logomarca"): (_RET_PJ, "os formulários do detalhe não levam o retorno"),
    ("profissional.py", "post_profissional"): ({"pendencia"}, "o aviso vem da agenda pela URL; o envio não o leva"),
    ("profissional.py", "post_assinatura"): ({"papel", "pendencia"}, "a tela não usa papel; o aviso vem pela URL"),
}


def _respostas_de_tela() -> list:
    respostas = []
    for arquivo in sorted((_RAIZ / "app" / "routers").glob("*.py")):
        for funcao in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for no in ast.walk(funcao):
                if not (isinstance(no, ast.Call) and getattr(no.func, "attr", "") == "TemplateResponse"):
                    continue
                if len(no.args) < 3 or not isinstance(no.args[1], ast.Constant):
                    continue
                contexto = no.args[2]
                if not isinstance(contexto, ast.Dict) or None in contexto.keys:
                    continue
                status = next((k.value for k in no.keywords if k.arg == "status_code"), None)
                volta = status is not None and not (isinstance(status, ast.Constant) and status.value == 200)
                chaves = {k.value for k in contexto.keys if isinstance(k, ast.Constant)}
                respostas.append((arquivo.name, funcao.name, no.args[1].value, volta, chaves))
    return respostas


def test_volta_com_erro_leva_as_chaves_da_abertura_da_tela():
    respostas = _respostas_de_tela()
    faltas = []
    for arquivo, funcao, tela, volta, chaves in respostas:
        aberturas = [r[4] for r in respostas if r[2] == tela and not r[3]]
        if not volta or not aberturas:
            continue
        permitidas = _VOLTA_SEM_CHAVE_DA_ABERTURA.get((arquivo, funcao), (set(), ""))[0]
        falta = min((sorted(a - chaves - _SO_NA_VOLTA - permitidas) for a in aberturas), key=len)
        if falta:
            faltas.append(f"{arquivo}:{funcao} ({tela}): {falta}")
    assert faltas == []
