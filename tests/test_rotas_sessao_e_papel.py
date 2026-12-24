import ast
import inspect
from pathlib import Path

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import iter_route_contexts

from app.dependencies import get_current_user, papel_permitido
from app.main import app

# Item 25.8 (F10-01): a sessão e o papel de cada rota ficam escritos aqui. Rota nova, ou rota que perdeu o
# Depends(get_current_user) ou o papel_permitido num refactor, faz o teste falhar até a tabela ser corrigida junto.
# Acesso: publica (sem sessão), todos (qualquer papel com sessão), gestao (administrador e colaborador), admin. Outra
# combinação aparece como papeis:<papel>+<papel>. Papel conferido dentro da função está em _PAPEL_NO_CORPO.
_TABELA = """
GET /                                                                 publica
GET /agendamentos/                                                    todos
GET /agendamentos/buscar                                              todos
GET /api/agenda-hoje                                                  todos
POST /api/editor/imagens/{contexto}                                   todos
GET /api/editor/imagens/{contexto}/{arquivo}                          todos
GET /api/pacientes                                                    todos
GET /api/ping                                                         publica
POST /api/v1/webhooks/pagamentos/asaas/{webhook_id_publico}           publica
GET /atendimento/                                                     todos
GET /atendimento/eventos                                              todos
GET /atendimento/fundo-eventos                                        todos
GET /atendimento/novo                                                 todos
POST /atendimento/novo                                                todos
GET /atendimento/operadoras/buscar                                    todos
POST /atendimento/pacientes/buscar                                    todos
GET /atendimento/profissionais/buscar                                 todos
GET /atendimento/relatorio                                            todos
GET /atendimento/relatorio/buscar                                     todos
GET /atendimento/selecionar-profissional                              todos
GET /atendimento/servicos/buscar                                      todos
GET /atendimento/servicos/buscar-todos                                todos
GET /atendimento/slots                                                todos
GET /atendimento/{agendamento_id}                                     todos
POST /atendimento/{agendamento_id}/anexos                             todos
DELETE /atendimento/{agendamento_id}/anexos/{anexo_id}                todos
GET /atendimento/{agendamento_id}/anexos/{anexo_id}/baixar            todos
GET /atendimento/{agendamento_id}/anexos/{anexo_id}/preview           todos
POST /atendimento/{agendamento_id}/converter                          todos
GET /atendimento/{agendamento_id}/editar                              todos
POST /atendimento/{agendamento_id}/editar                             todos
POST /atendimento/{agendamento_id}/mover                              todos
POST /atendimento/{agendamento_id}/optin-conceder                     todos
POST /atendimento/{agendamento_id}/reabrir                            todos
POST /atendimento/{agendamento_id}/reenviar                           todos
POST /atendimento/{agendamento_id}/remarcar                           todos
POST /atendimento/{agendamento_id}/servicos                           todos
GET /atendimento/{agendamento_id}/servicos/novo                       todos
GET /atendimento/{agendamento_id}/servicos/{rel_id}/editar            todos
POST /atendimento/{agendamento_id}/servicos/{rel_id}/editar           todos
POST /atendimento/{agendamento_id}/servicos/{rel_id}/remover          todos
POST /atendimento/{agendamento_id}/status                             todos
GET /calendario/                                                      gestao
GET /calendario/buscar                                                gestao
GET /calendario/importar                                              gestao
POST /calendario/importar/analisar                                    gestao
POST /calendario/importar/confirmar                                   gestao
GET /calendario/novo                                                  gestao
POST /calendario/novo                                                 gestao
POST /calendario/{evento_id}/ativar                                   gestao
POST /calendario/{evento_id}/desativar                                gestao
GET /calendario/{evento_id}/editar                                    gestao
POST /calendario/{evento_id}/editar                                   gestao
POST /csp-relatorio                                                   publica
GET /dashboard/                                                       todos
GET /dashboard/agendamentos/bloco/{periodo}                           todos
GET /dashboard/documentos/bloco/{periodo}                             todos
GET /dashboard/mensagens/bloco/{periodo}                              gestao
GET /documentos/                                                      todos
GET /documentos/buscar                                                todos
GET /documentos/modelos/                                              gestao
GET /documentos/modelos/buscar                                        todos
GET /documentos/modelos/buscar-lista                                  gestao
GET /documentos/modelos/importar                                      gestao
POST /documentos/modelos/importar/analisar                            gestao
POST /documentos/modelos/importar/confirmar                           gestao
GET /documentos/modelos/novo                                          gestao
POST /documentos/modelos/novo                                         gestao
POST /documentos/modelos/{modelo_id}/ativar                           gestao
GET /documentos/modelos/{modelo_id}/conteudo-interpolado              todos
POST /documentos/modelos/{modelo_id}/desativar                        gestao
GET /documentos/modelos/{modelo_id}/editar                            gestao
POST /documentos/modelos/{modelo_id}/editar                           gestao
GET /documentos/novo                                                  todos
POST /documentos/novo                                                 todos
GET /documentos/pessoa/{pessoa_id}                                    todos
GET /documentos/pessoa/{pessoa_id}/buscar                             todos
GET /documentos/{documento_id}                                        todos
POST /documentos/{documento_id}/assinar-icp                           todos
GET /documentos/{documento_id}/baixar-icp                             publica
POST /documentos/{documento_id}/cancelar                              todos
GET /documentos/{documento_id}/download-icp                           todos
GET /documentos/{documento_id}/editar                                 todos
POST /documentos/{documento_id}/editar                                todos
POST /documentos/{documento_id}/enviar-whatsapp                       todos
GET /documentos/{documento_id}/finalizar                              todos
POST /documentos/{documento_id}/finalizar                             todos
GET /documentos/{documento_id}/imprimir                               todos
POST /documentos/{documento_id}/reabrir                               todos
POST /documentos/{documento_id}/remover                               todos
GET /documentos/{documento_id}/validar-qr/{hash}                      publica
GET /documentos/{documento_id}/verificar                              publica
GET /financeiro/                                                      gestao
GET /financeiro/categorias/                                           gestao
GET /financeiro/categorias/buscar                                     gestao
GET /financeiro/categorias/buscar-filtro                              gestao
GET /financeiro/categorias/importar                                   gestao
POST /financeiro/categorias/importar/analisar                         gestao
POST /financeiro/categorias/importar/confirmar                        gestao
GET /financeiro/categorias/nova                                       gestao
POST /financeiro/categorias/nova                                      gestao
POST /financeiro/categorias/{categoria_id}/ativar                     gestao
POST /financeiro/categorias/{categoria_id}/desativar                  gestao
GET /financeiro/categorias/{categoria_id}/editar                      gestao
POST /financeiro/categorias/{categoria_id}/editar                     gestao
GET /financeiro/comissoes                                             gestao
GET /financeiro/comissoes/minhas                                      todos
GET /financeiro/comissoes/minhas/buscar                               todos
POST /financeiro/comissoes/{usuario_id_profissional}/pagar            gestao
GET /financeiro/lotes/novo                                            gestao
POST /financeiro/lotes/novo                                           gestao
GET /financeiro/lotes/tabela                                          gestao
GET /financeiro/operadoras/                                           gestao
GET /financeiro/operadoras/buscar                                     gestao
GET /financeiro/operadoras/buscar-filtro                              gestao
GET /financeiro/operadoras/nova                                       gestao
POST /financeiro/operadoras/nova                                      gestao
POST /financeiro/operadoras/{operadora_id}/ativar                     gestao
POST /financeiro/operadoras/{operadora_id}/desativar                  gestao
GET /financeiro/operadoras/{operadora_id}/editar                      gestao
POST /financeiro/operadoras/{operadora_id}/editar                     gestao
GET /financeiro/transacoes/                                           gestao
GET /financeiro/transacoes/buscar                                     gestao
GET /financeiro/transacoes/nova                                       gestao
POST /financeiro/transacoes/nova                                      gestao
POST /financeiro/transacoes/recebimento-particular                    gestao
GET /financeiro/transacoes/{transacao_id}                             gestao
POST /financeiro/transacoes/{transacao_id}/baixa                      gestao
POST /financeiro/transacoes/{transacao_id}/cancelar                   gestao
POST /financeiro/transacoes/{transacao_id}/cobranca-whatsapp          gestao
GET /financeiro/transacoes/{transacao_id}/editar                      gestao
POST /financeiro/transacoes/{transacao_id}/editar                     gestao
POST /financeiro/transacoes/{transacao_id}/estorno                    admin
POST /financeiro/transacoes/{transacao_id}/limpar-cobranca            gestao
GET /identity/aceitar-convite/{token}                                 publica
POST /identity/aceitar-convite/{token}                                publica
GET /identity/alterar-senha                                           todos
POST /identity/alterar-senha                                          todos
GET /identity/certificado                                             todos
POST /identity/certificado/importar                                   todos
POST /identity/certificado/importar-a3                                todos
POST /identity/certificado/revogar                                    todos
GET /identity/configuracoes                                           todos
GET /identity/configuracoes/email                                     admin
POST /identity/configuracoes/email                                    admin
POST /identity/configuracoes/email/teste                              admin
GET /identity/configuracoes/identidade                                admin
POST /identity/configuracoes/identidade                               admin
POST /identity/configuracoes/identidade/imagens                       admin
GET /identity/configuracoes/identidade/previa/{arquivo}               admin
POST /identity/configuracoes/importacao                               admin
GET /identity/configuracoes/perfil                                    todos
POST /identity/configuracoes/perfil                                   todos
POST /identity/configuracoes/perfil/logomarca                         todos
POST /identity/configuracoes/perfil/logomarca/remover                 todos
GET /identity/configuracoes/perfil/logomarca/{nome_arquivo}           todos
GET /identity/configuracoes/whatsapp                                  admin
POST /identity/configuracoes/whatsapp                                 admin
POST /identity/encerrar                                               todos
GET /identity/horarios                                                todos
POST /identity/horarios                                               todos
GET /identity/login                                                   publica
POST /identity/login                                                  publica
GET /identity/logout                                                  publica
GET /identity/pagamentos/credenciais/                                 admin
GET /identity/pagamentos/credenciais/nova                             admin
POST /identity/pagamentos/credenciais/nova                            admin
POST /identity/pagamentos/credenciais/{credencial_id}/ativar          admin
GET /identity/pagamentos/credenciais/{credencial_id}/chave            admin
POST /identity/pagamentos/credenciais/{credencial_id}/chave           admin
POST /identity/pagamentos/credenciais/{credencial_id}/desativar       admin
GET /identity/pagamentos/empresas/                                    admin
GET /identity/pagamentos/empresas/buscar                              admin
GET /identity/pagamentos/empresas/nova                                admin
POST /identity/pagamentos/empresas/nova                               admin
POST /identity/pagamentos/empresas/{empresa_id}/ativar                admin
POST /identity/pagamentos/empresas/{empresa_id}/desativar             admin
GET /identity/pagamentos/empresas/{empresa_id}/editar                 admin
POST /identity/pagamentos/empresas/{empresa_id}/editar                admin
GET /identity/pj                                                      todos
POST /identity/pj                                                     todos
POST /identity/pj/logomarca                                           todos
POST /identity/pj/logomarca/remover                                   todos
GET /identity/recuperar-senha                                         publica
POST /identity/recuperar-senha                                        publica
GET /identity/recuperar-senha/codigo                                  publica
POST /identity/recuperar-senha/confirmar                              publica
GET /identity/redefinir-senha                                         todos
POST /identity/redefinir-senha                                        todos
GET /identity/setup                                                   publica
POST /identity/setup                                                  publica
GET /identity/usuarios/                                               gestao
GET /identity/usuarios/auditoria                                      admin
GET /identity/usuarios/auditoria/buscar                               admin
GET /identity/usuarios/auditoria/buscar-usuario                       admin
GET /identity/usuarios/buscar                                         gestao
POST /identity/usuarios/convite                                       gestao
GET /identity/usuarios/convites                                       gestao
POST /identity/usuarios/convites/{convite_id}/enviar-whatsapp         gestao
POST /identity/usuarios/convites/{convite_id}/revogar                 gestao
GET /identity/usuarios/importar                                       admin
POST /identity/usuarios/importar/analisar                             admin
POST /identity/usuarios/importar/confirmar                            admin
GET /identity/usuarios/{usuario_id}                                   gestao
POST /identity/usuarios/{usuario_id}/ativar                           gestao
POST /identity/usuarios/{usuario_id}/desativar                        gestao
POST /identity/usuarios/{usuario_id}/enviar-codigo-verificacao        gestao
GET /identity/usuarios/{usuario_id}/profissional                      gestao
POST /identity/usuarios/{usuario_id}/profissional                     gestao
GET /identity/usuarios/{usuario_id}/transferir-administrador          admin
POST /identity/usuarios/{usuario_id}/transferir-administrador         admin
GET /identity/usuarios/{usuario_id}/trocar-papel                      admin
POST /identity/usuarios/{usuario_id}/trocar-papel                     admin
GET /implantacao/descartes/{descarte_id}/linhas.zip                   admin
GET /implantacao/pacotes                                              admin
POST /implantacao/pacotes                                             admin
POST /implantacao/pacotes/{uuid}/chunks/{numero}                      admin
GET /implantacao/pacotes/{uuid}/diagnostico/{lote_id}                 admin
POST /implantacao/pacotes/{uuid}/diagnostico/{lote_id}/descartar      admin
GET /implantacao/pacotes/{uuid}/diagnostico/{lote_id}/ocorrencias.csv admin
POST /implantacao/pacotes/{uuid}/executar                             admin
POST /implantacao/pacotes/{uuid}/finalizar                            admin
GET /implantacao/pacotes/{uuid}/mapeamento                            admin
POST /implantacao/pacotes/{uuid}/mapeamento                           admin
GET /implantacao/pacotes/{uuid}/painel/{lote_id}                      admin
GET /implantacao/pacotes/{uuid}/painel/{lote_id}/progresso            admin
GET /implantacao/pacotes/{uuid}/status                                admin
GET /implantacao/usuarios/buscar                                      admin
GET /manifest.webmanifest                                             publica
GET /mensageria/                                                      gestao
GET /mensageria/audit-log/                                            gestao
GET /mensageria/audit-log/buscar                                      gestao
GET /mensageria/chat                                                  gestao
GET /mensageria/chat/buscar                                           gestao
POST /mensageria/chat/conversa                                        gestao
GET /mensageria/chat/drawer                                           gestao
GET /mensageria/chat/midia/{recebida_id}                              gestao
GET /mensageria/chat/nao-lidas                                        gestao
GET /mensageria/chat/nova-mensagem                                    gestao
POST /mensageria/chat/nova-mensagem                                   gestao
POST /mensageria/chat/nova-mensagem/abrir                             gestao
POST /mensageria/chat/pedir-numero                                    gestao
POST /mensageria/chat/responder                                       gestao
POST /mensageria/chat/salvar-contato                                  gestao
POST /mensageria/chat/salvar-contato/abrir                            gestao
POST /mensageria/chat/vincular-contato                                gestao
POST /mensageria/chat/vincular-contato/abrir                          gestao
POST /mensageria/chat/vincular-contato/buscar                         gestao
GET /mensageria/fila                                                  gestao
GET /mensageria/fila/buscar                                           gestao
GET /mensageria/fila/nova                                             gestao
POST /mensageria/fila/nova                                            gestao
POST /mensageria/fila/{id}/cancelar                                   gestao
GET /mensageria/fila/{id}/editar                                      gestao
POST /mensageria/fila/{id}/editar                                     gestao
GET /mensageria/fila/{id}/ver                                         gestao
GET /mensageria/mensagens-recebidas/                                  gestao
GET /mensageria/mensagens-recebidas/buscar                            gestao
GET /mensageria/optin                                                 gestao
GET /mensageria/optin/                                                gestao
GET /mensageria/optin/buscar                                          gestao
POST /mensageria/optin/conceder                                       gestao
POST /mensageria/optin/revogar                                        gestao
GET /mensageria/templates/                                            gestao
GET /mensageria/templates/buscar                                      gestao
GET /mensageria/templates/{nome}/params-form                          gestao
POST /mensageria/templates/{template_id}/excluir                      admin
POST /mensageria/templates/{template_id}/finalidade                   gestao
GET /offline                                                          publica
GET /pacientes/                                                       gestao
GET /pacientes/buscar                                                 gestao
GET /pacientes/novo                                                   todos
POST /pacientes/novo                                                  todos
POST /pacientes/novo-inline                                           todos
GET /pacientes/{paciente_id}                                          todos
POST /pacientes/{paciente_id}/anexos                                  todos
DELETE /pacientes/{paciente_id}/anexos/{anexo_id}                     todos
GET /pacientes/{paciente_id}/anexos/{anexo_id}/baixar                 todos
POST /pacientes/{paciente_id}/anexos/{anexo_id}/editar-data           todos
GET /pacientes/{paciente_id}/anexos/{anexo_id}/preview                todos
POST /pacientes/{paciente_id}/desativar                               gestao
GET /pacientes/{paciente_id}/editar                                   todos
POST /pacientes/{paciente_id}/editar                                  todos
GET /pacientes/{paciente_id}/perfil-clinico                           todos
GET /pacientes/{paciente_id}/perfil-clinico/agendamentos              todos
GET /pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar       todos
GET /pacientes/{paciente_id}/perfil-clinico/arquivos                  todos
GET /pacientes/{paciente_id}/perfil-clinico/arquivos/buscar           todos
GET /pacientes/{paciente_id}/perfil-clinico/documentos                todos
GET /pacientes/{paciente_id}/perfil-clinico/documentos/buscar         todos
GET /pacientes/{paciente_id}/perfil-clinico/evolucao                  todos
GET /pacientes/{paciente_id}/perfil-clinico/evolucao/buscar           todos
GET /pacientes/{paciente_id}/perfil-clinico/galeria                   todos
GET /pacientes/{paciente_id}/perfil-clinico/galeria/buscar            todos
GET /pacientes/{paciente_id}/perfil-clinico/mensagens                 todos
GET /pacientes/{paciente_id}/perfil-clinico/mensagens/buscar          todos
POST /pacientes/{paciente_id}/reativar                                gestao
GET /pacientes/{paciente_id}/responsaveis                             todos
POST /pacientes/{paciente_id}/responsaveis                            todos
DELETE /pacientes/{paciente_id}/responsaveis/{rel_id}                 todos
POST /pacientes/{paciente_id}/responsaveis/{rel_id}/principal         todos
GET /pagamentos/r/{token}                                             publica
GET /pessoas-juridicas/                                               admin
GET /pessoas-juridicas/buscar                                         admin
GET /pessoas-juridicas/nova                                           admin
POST /pessoas-juridicas/nova                                          admin
GET /pessoas-juridicas/{pj_id}                                        admin
POST /pessoas-juridicas/{pj_id}/ativar                                admin
POST /pessoas-juridicas/{pj_id}/desativar                             admin
POST /pessoas-juridicas/{pj_id}/desvincular                           admin
GET /pessoas-juridicas/{pj_id}/editar                                 admin
POST /pessoas-juridicas/{pj_id}/editar                                admin
POST /pessoas-juridicas/{pj_id}/excluir                               admin
POST /pessoas-juridicas/{pj_id}/logomarca                             admin
POST /pessoas-juridicas/{pj_id}/logomarca/remover                     admin
GET /pessoas-juridicas/{pj_id}/logomarca/{nome_arquivo}               admin
POST /pessoas-juridicas/{pj_id}/vincular                              admin
GET /pessoas/                                                         gestao
GET /pessoas/buscar                                                   gestao
POST /pessoas/buscar-pessoa                                           todos
GET /pessoas/duplicidades                                             admin
GET /pessoas/duplicidades/lista                                       admin
POST /pessoas/duplicidades/nao-duplicidade                            admin
POST /pessoas/duplicidades/{marca_id}/desfazer                        admin
GET /pessoas/novo                                                     gestao
POST /pessoas/novo                                                    gestao
POST /pessoas/novo-inline                                             todos
POST /pessoas/possiveis-duplicadas                                    todos
GET /pessoas/{mantida_id}/mesclar/{absorvida_id}                      admin
POST /pessoas/{mantida_id}/mesclar/{absorvida_id}                     admin
GET /pessoas/{pessoa_id}                                              gestao
GET /pessoas/{pessoa_id}/editar                                       gestao
POST /pessoas/{pessoa_id}/editar                                      gestao
GET /pessoas/{pessoa_id}/mesclar                                      admin
POST /pessoas/{pessoa_id}/mesclar/buscar                              admin
POST /pessoas/{pessoa_id}/optin                                       todos
GET /pessoas/{pessoa_id}/optin-widget                                 todos
POST /pessoas/{pessoa_id}/optout                                      todos
POST /pessoas/{pessoa_id}/tornar-usuario                              gestao
GET /pops/                                                            gestao
POST /pops/                                                           admin
GET /pops/buscar                                                      gestao
POST /pops/caderno                                                    gestao
GET /pops/categorias/                                                 admin
POST /pops/categorias/                                                admin
GET /pops/categorias/buscar                                           admin
GET /pops/categorias/buscar-filtro                                    gestao
GET /pops/categorias/importar                                         admin
POST /pops/categorias/importar/analisar                               admin
POST /pops/categorias/importar/confirmar                              admin
GET /pops/categorias/novo                                             admin
POST /pops/categorias/{categoria_id}                                  admin
GET /pops/categorias/{categoria_id}/editar                            admin
POST /pops/categorias/{categoria_id}/inativar                         admin
POST /pops/categorias/{categoria_id}/reativar                         admin
GET /pops/importar                                                    admin
POST /pops/importar/analisar                                          admin
POST /pops/importar/confirmar                                         admin
GET /pops/novo                                                        admin
GET /pops/orgaos/buscar-filtro                                        gestao
POST /pops/{modelo_id}                                                admin
GET /pops/{modelo_id}/editar                                          admin
GET /pops/{modelo_id}/imprimir                                        gestao
POST /pops/{modelo_id}/inativar                                       admin
POST /pops/{modelo_id}/pdf                                            gestao
POST /pops/{modelo_id}/reativar                                       admin
GET /profissional/                                                    todos
POST /profissional/                                                   todos
POST /profissional/assinatura                                         todos
POST /profissional/assinatura/remover                                 todos
GET /profissional/assinatura/{nome_arquivo}                           todos
GET /profissional/buscar-responsavel                                  todos
GET /prontuarios/agendamento/{agendamento_id}                         todos
GET /prontuarios/modelos/                                             gestao
GET /prontuarios/modelos/buscar                                       todos
GET /prontuarios/modelos/buscar-lista                                 gestao
GET /prontuarios/modelos/importar                                     gestao
POST /prontuarios/modelos/importar/analisar                           gestao
POST /prontuarios/modelos/importar/confirmar                          gestao
GET /prontuarios/modelos/novo                                         gestao
POST /prontuarios/modelos/novo                                        gestao
POST /prontuarios/modelos/{modelo_id}/ativar                          gestao
GET /prontuarios/modelos/{modelo_id}/conteudo                         todos
POST /prontuarios/modelos/{modelo_id}/desativar                       gestao
GET /prontuarios/modelos/{modelo_id}/editar                           gestao
POST /prontuarios/modelos/{modelo_id}/editar                          gestao
GET /prontuarios/novo/{agendamento_id}                                todos
POST /prontuarios/novo/{agendamento_id}                               todos
GET /prontuarios/{prontuario_id}                                      todos
GET /prontuarios/{prontuario_id}/assinar                              todos
POST /prontuarios/{prontuario_id}/assinar                             todos
GET /prontuarios/{prontuario_id}/editar                               todos
POST /prontuarios/{prontuario_id}/editar                              todos
POST /prontuarios/{prontuario_id}/reabrir                             todos
POST /prontuarios/{prontuario_id}/remover                             todos
GET /servicos/                                                        gestao
GET /servicos/buscar                                                  gestao
GET /servicos/importar                                                gestao
POST /servicos/importar/analisar                                      gestao
POST /servicos/importar/confirmar                                     gestao
GET /servicos/novo                                                    gestao
POST /servicos/novo                                                   gestao
POST /servicos/{servico_id}/agenda/adicionar                          gestao
POST /servicos/{servico_id}/agenda/remover                            gestao
POST /servicos/{servico_id}/ativar                                    gestao
POST /servicos/{servico_id}/desativar                                 gestao
GET /servicos/{servico_id}/editar                                     gestao
POST /servicos/{servico_id}/editar                                    gestao
GET /sobre                                                            publica
GET /sobre/{nome}                                                     publica
GET /static/img/marca/favicon.png                                     publica
GET /static/img/marca/icon-192.png                                    publica
GET /static/img/marca/icon-512.png                                    publica
GET /static/img/marca/icone.png                                       publica
GET /static/img/marca/logo.png                                        publica
GET /sw.js                                                            publica
GET /whatsapp/                                                        admin
GET /whatsapp/config                                                  admin
GET /whatsapp/fila                                                    admin
POST /whatsapp/fila                                                   admin
POST /whatsapp/fila/{msg_id}/cancelar                                 admin
GET /whatsapp/optin/{pessoa_id}                                       admin
POST /whatsapp/optin/{pessoa_id}                                      admin
POST /whatsapp/optout/{pessoa_id}                                     admin
GET /whatsapp/status                                                  admin
POST /whatsapp/templates/sincronizar                                  admin
GET /whatsapp/templates/total                                         admin
GET /whatsapp/webhook                                                 publica
POST /whatsapp/webhook                                                publica
"""

_TODOS = frozenset({"administrador", "colaborador", "profissional"})
_ACESSO = {
    _TODOS: "todos",
    frozenset({"administrador", "colaborador"}): "gestao",
    frozenset({"administrador"}): "admin",
}


def _dependencias(dependant):
    for sub in dependant.dependencies:
        yield sub.call
        yield from _dependencias(sub)


def _acesso(rota) -> str:
    chamadas = list(_dependencias(rota.dependant))
    if get_current_user not in chamadas:
        return "publica"
    papeis = set(_TODOS)
    for chamada in chamadas:
        if getattr(chamada, "__qualname__", "") == "papel_permitido.<locals>._dependencia":
            papeis &= set(inspect.getclosurevars(chamada).nonlocals["papeis"])
    return _ACESSO.get(frozenset(papeis), "papeis:" + "+".join(sorted(papeis)))


def _mapa(aplicacao) -> dict:
    return {
        (metodo, rota.path): _acesso(rota)
        for rota in iter_route_contexts(aplicacao.routes)
        if hasattr(rota, "dependant")
        for metodo in rota.methods
    }


def _tabela() -> dict:
    linhas = [linha.split() for linha in _TABELA.strip().splitlines()]
    return {(metodo, caminho): acesso for metodo, caminho, acesso in linhas}


def test_toda_rota_tem_a_sessao_e_o_papel_da_tabela():
    atual, escrito = _mapa(app), _tabela()
    diferencas = sorted(
        f"{metodo} {caminho}: tabela={escrito.get((metodo, caminho))} rota={atual.get((metodo, caminho))}"
        for metodo, caminho in atual.keys() | escrito.keys()
        if atual.get((metodo, caminho)) != escrito.get((metodo, caminho))
    )
    assert diferencas == []


def test_mapa_le_a_sessao_e_o_papel_da_rota_e_do_router():
    mini = FastAPI()
    gestao = APIRouter(dependencies=[Depends(papel_permitido("administrador", "colaborador"))])

    @mini.get("/aberta")
    def aberta():
        return {}

    @mini.get("/logado")
    def logado(usuario_id: int = Depends(get_current_user)):
        return {}

    @gestao.get("/lista")
    def lista():
        return {}

    @gestao.post("/apagar", dependencies=[Depends(papel_permitido("administrador"))])
    def apagar():
        return {}

    @mini.get("/so-profissional", dependencies=[Depends(papel_permitido("profissional"))])
    def so_profissional():
        return {}

    mini.include_router(gestao, prefix="/gestao")
    assert _mapa(mini) == {
        ("GET", "/aberta"): "publica",
        ("GET", "/logado"): "todos",
        ("GET", "/gestao/lista"): "gestao",
        ("POST", "/gestao/apagar"): "admin",
        ("GET", "/so-profissional"): "papeis:profissional",
    }


# Item 19.186: funções dos routers que recusam ou desviam pelo papel no próprio corpo. A tabela de cima não as vê (a
# rota aparece como "todos"). A conferência de dono (eh_dono_ou_gestor, _acesso_permitido) é outra regra e fica fora.
_PAPEL_NO_CORPO = {
    "app/routers/atendimento.py::selecionar_profissional": "profissional volta para a própria agenda",
    "app/routers/pacientes.py::get_editar": "profissional só edita vindo do atendimento (ret_source)",
    "app/routers/pacientes.py::post_editar": "profissional só edita vindo do atendimento (ret_source)",
    "app/routers/pessoas.py::_exigir_pessoa_do_usuario": "profissional só mexe no consentimento de quem atende",
}
_ROUTERS = Path(__file__).resolve().parents[1] / "app" / "routers"


def _compara_papel(teste) -> bool:
    comparacoes = [no for no in ast.walk(teste) if isinstance(no, ast.Compare)]
    return any(isinstance(x, ast.Name) and x.id == "papel" for no in comparacoes for x in (no.left, *no.comparators))


def _recusa_ou_desvia(no) -> bool:
    if isinstance(no, ast.Return):
        return isinstance(no.value, ast.Call) and ast.unparse(no.value.func).endswith("RedirectResponse")
    return isinstance(no, ast.Raise)


def _recusas_por_papel(texto: str) -> set:
    achadas = set()
    for funcao in ast.walk(ast.parse(texto)):
        if not isinstance(funcao, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for no in ast.walk(funcao):
            if isinstance(no, ast.If) and _compara_papel(no.test):
                if any(_recusa_ou_desvia(x) for parte in no.body + no.orelse for x in ast.walk(parte)):
                    achadas.add(funcao.name)
    return achadas


def test_papel_conferido_no_corpo_da_rota_esta_na_tabela():
    achadas = {
        f"app/routers/{arquivo.name}::{funcao}"
        for arquivo in _ROUTERS.glob("*.py")
        for funcao in _recusas_por_papel(arquivo.read_text(encoding="utf-8"))
    }
    assert achadas == set(_PAPEL_NO_CORPO)


@pytest.mark.parametrize(
    "corpo, achadas",
    [
        ('if papel == "profissional":\n        raise ErroTela("x", 403)', {"rota"}),
        ('if ativo and papel not in ("administrador",):\n        raise ErroTela("x", 403)', {"rota"}),
        ('if papel == "administrador":\n        pass\n    else:\n        raise ErroTela("x", 403)', {"rota"}),
        ('if papel != "administrador":\n        return RedirectResponse(url="/")', {"rota"}),
        ('if papel != "administrador":\n        fonte = "auto"', set()),
        ('if not eh_dono_ou_gestor(dono, usuario_id, papel):\n        raise ErroTela("x", 403)', set()),
    ],
    ids=["recusa", "recusa_composta", "recusa_no_else", "desvio", "so_muda_valor", "conferencia_de_dono"],
)
def test_recusa_por_papel_no_corpo_e_achada(corpo, achadas):
    assert _recusas_por_papel(f"def rota(papel):\n    {corpo}\n") == achadas
