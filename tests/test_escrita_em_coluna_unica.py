import ast
import re
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent
_ESCRITA = re.compile(r"\b(INSERT\s+INTO|UPDATE)\s+(\w+)\b(.*)", re.IGNORECASE | re.DOTALL)
_SEM_ERRO_DE_UNICIDADE = re.compile(r"\bINSERT\s+OR\s+(?:IGNORE|REPLACE)\b|\bON\s+CONFLICT\b", re.IGNORECASE)
_ESCRITA_MONTADA = re.compile(r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM)\b", re.IGNORECASE)

_GERADO = "valor gerado pelo sistema, nunca digitado"
_NULO = "grava NULL ou só diminui o que o índice conta"

# Item 1.18: cada escrita em coluna de índice UNIQUE diz por que não chega ao usuário como erro 500.
_COBERTURA = {
    "app/database.py::run_migrations::schema_migrations": _GERADO + " (versão da migration, na partida)",
    "app/repositories/documento_aceites.py::registrar::documento_aceites": (
        "IntegrityError tratado: aceite repetido devolve False"
    ),
    "app/repositories/documentos.py::assinar::documentos": (
        _GERADO + " (proximo_numero_documento, dentro da transação de finalizar)"
    ),
    "app/repositories/documentos.py::limpar_assinatura::documentos": _NULO,
    "app/repositories/email_config.py::criar_config::usuario_email_config": (
        "configuração relida dentro da transação (email_config.salvar)"
    ),
    "app/repositories/email_config.py::transferir_para_usuario::usuario_email_config": (
        "a troca de administrador recusa antes, na mesma transação, o destino que já tem a sua"
    ),
    "app/repositories/financeiro.py::atualizar_categoria::categorias_financeiras": (
        "IntegrityError traduzido (financeiro.atualizar_categoria); importação confere o nome dentro da "
        "transação do lote"
    ),
    "app/repositories/financeiro.py::atualizar_operadora::operadoras": (
        "IntegrityError traduzido (financeiro.atualizar_operadora)"
    ),
    "app/repositories/financeiro.py::criar_categoria::categorias_financeiras": (
        "IntegrityError traduzido (financeiro.criar_categoria); importação confere o nome dentro da transação do lote"
    ),
    "app/repositories/financeiro.py::criar_operadora::operadoras": (
        "IntegrityError traduzido (financeiro.criar_operadora); implantação procura o nome antes, na transação do lote"
    ),
    "app/repositories/financeiro.py::vincular_agendamento::transacao_agendamentos": (
        "IntegrityError traduzido (financeiro.montar_lote); o recebimento particular vincula um agendamento a"
        " uma transação nova"
    ),
    "app/repositories/identity.py::alterar_papel::usuarios": (
        "o papel novo nunca é administrador (identity_usuarios.alterar_papel recusa)"
    ),
    "app/repositories/identity.py::atualizar_perfil_usuario::usuarios": (
        "e-mail conferido dentro da transação (identity.atualizar_perfil)"
    ),
    "app/repositories/identity.py::criar_codigo_verificacao::codigos_verificacao_whatsapp": _GERADO + " (token)",
    "app/repositories/identity.py::criar_convite::convites_usuario": _GERADO + " (token)",
    "app/repositories/identity.py::criar_pessoa_e_usuario::pessoas": (
        "primeiro acesso: banco sem usuário ativo, conferido dentro da transação"
    ),
    "app/repositories/identity.py::criar_pessoa_e_usuario::usuarios": (
        "primeiro acesso: banco sem usuário ativo, conferido dentro da transação"
    ),
    "app/repositories/identity.py::criar_pessoa_e_usuario_com_papel::pessoas": (
        "IntegrityError traduzido (identity_usuarios.aceitar_convite)"
    ),
    "app/repositories/identity.py::criar_pessoa_e_usuario_com_papel::usuarios": (
        "IntegrityError traduzido (identity_usuarios.aceitar_convite)"
    ),
    "app/repositories/identity.py::criar_usuario_para_pessoa::usuarios": (
        "IntegrityError traduzido (criar_usuario_para_pessoa, aceitar_convite e criacao_profissionais)"
    ),
    "app/repositories/identity.py::obter_usuario_sistema::pessoas": (
        "usuário técnico relido dentro da transação antes de criar"
    ),
    "app/repositories/identity.py::obter_usuario_sistema::usuarios": (
        "usuário técnico relido dentro da transação antes de criar"
    ),
    "app/repositories/identity.py::registrar_uso_codigo_primeiro_acesso::primeiro_acesso_codigos_usados": (
        "código usado conferido dentro da transação (identity.registrar_primeiro_usuario)"
    ),
    "app/repositories/identity.py::transferir_administrador::usuarios": (
        "rebaixa o atual antes de promover o destino, com o papel conferido dentro da transação"
    ),
    "app/repositories/implantacao.py::buscar_ou_criar_origem::implantacao_origens": (
        "origem procurada por normalize() antes, na transação do lote (orquestrador.executar_pipeline)"
    ),
    "app/repositories/mensageria.py::atualizar_finalidade_template::wapp_templates": (
        "IntegrityError traduzido na rota (mensageria.atualizar_finalidade)"
    ),
    "app/repositories/pagamentos.py::ativar_credencial::pagamento_credenciais": (
        "desliga antes a outra credencial ativa do mesmo titular, na mesma transação"
    ),
    "app/repositories/pagamentos.py::atualizar_gateway_transacao::transacoes_financeiras": (
        _GERADO + " (identificadores do gateway)"
    ),
    "app/repositories/pagamentos.py::criar_credencial::pagamento_credenciais": (
        "nasce inativa, fora do índice parcial; " + _GERADO + " (webhook_id_publico)"
    ),
    "app/repositories/pagamentos.py::desativar_credencial::pagamento_credenciais": _NULO,
    "app/repositories/pagamentos.py::registrar_cobranca_anterior::cobrancas_anteriores": (
        _GERADO + " (identificador do gateway)"
    ),
    "app/repositories/pagamentos.py::transferir_credenciais_pj::pagamento_credenciais": (
        "a troca de administrador recusa antes, na mesma transação, o destino com credencial de empresa ativa"
    ),
    "app/repositories/pessoas.py::adicionar_responsavel::paciente_responsaveis": (
        "IntegrityError traduzido (pessoas.vincular_responsavel)"
    ),
    "app/repositories/pessoas.py::atualizar_pessoa::pessoas": (
        "IntegrityError traduzido (atualizar_dados_paciente e atualizar_pessoa_standalone)"
    ),
    "app/repositories/pessoas.py::completar_campos_vazios::pessoas": (
        "IntegrityError traduzido (identity_usuarios.aceitar_convite)"
    ),
    "app/repositories/pessoas.py::criar_paciente::pacientes": (
        "IntegrityError traduzido (criar_paciente_completo); criar_paciente_para_pessoa confere dentro da transação"
    ),
    "app/repositories/pessoas.py::criar_pessoa::pessoas": (
        "IntegrityError traduzido (criar_paciente_completo, criar_pessoa_standalone, criacao_profissionais); "
        "criar_contato_whatsapp grava sem CPF"
    ),
    "app/repositories/pessoas.py::definir_principal::paciente_responsaveis": (
        "tira o principal dos outros antes de marcar o novo, na mesma transação"
    ),
    "app/repositories/pessoas.py::reativar_responsavel::paciente_responsaveis": (
        "principal conferido dentro da transação (pessoas.vincular_responsavel), como em adicionar_responsavel"
    ),
    "app/repositories/pessoas.py::remover_responsavel::paciente_responsaveis": _NULO,
    "app/repositories/pessoas_juridicas.py::atualizar::pessoas_juridicas": (
        "IntegrityError traduzido (pessoas_juridicas.atualizar)"
    ),
    "app/repositories/pessoas_juridicas.py::criar::pessoas_juridicas": (
        "IntegrityError traduzido (pessoas_juridicas.criar)"
    ),
    "app/repositories/pessoas_mesclagem.py::gravar_responsavel::paciente_responsaveis": (
        "a mesclagem apaga o vínculo repetido e o principal que sobraria, dentro da transação"
    ),
    "app/repositories/pessoas_mesclagem.py::limpar_cpf::pessoas": _NULO,
    "app/repositories/pessoas_mesclagem.py::mudar_pessoa_do_paciente::pacientes": (
        "só quando a pessoa mantida não é paciente, conferido dentro da transação da mesclagem"
    ),
    "app/repositories/pops.py::atualizar_categoria::pop_categorias": (
        "IntegrityError traduzido (pops.atualizar_categoria); importação confere o nome dentro da transação do lote"
    ),
    "app/repositories/pops.py::atualizar_modelo::pop_modelos": (
        "IntegrityError traduzido (pops.atualizar_modelo); importação confere o código dentro da transação do lote"
    ),
    "app/repositories/pops.py::criar_categoria::pop_categorias": (
        "IntegrityError traduzido (pops.criar_categoria); importação confere o nome dentro da transação do lote"
    ),
    "app/repositories/pops.py::criar_modelo::pop_modelos": (
        "IntegrityError traduzido (pops.criar_modelo); importação confere o código dentro da transação do lote"
    ),
    "app/repositories/profissional.py::criar::profissional": (
        "cadastro relido dentro da transação (profissional.salvar e salvar_assinatura_imagem)"
    ),
    "app/repositories/servicos.py::atualizar_servico::servicos": "IntegrityError traduzido (servicos.atualizar)",
    "app/repositories/servicos.py::criar_servico::servicos": "IntegrityError traduzido (servicos.criar)",
    "app/repositories/whatsapp_config.py::transferir_para_usuario::usuario_whatsapp_config": (
        "a troca de administrador recusa antes, na mesma transação, o destino que já tem a sua"
    ),
    "app/repositories/whatsapp_config.py::upsert::usuario_whatsapp_config": (
        "configuração relida dentro da transação (whatsapp_config.salvar)"
    ),
    "app/services/implantacao/loader_pacientes.py::carregar::pacientes": (
        "procura o paciente da pessoa antes, na transação do lote"
    ),
    "app/services/implantacao/loader_pessoas.py::carregar::pessoas": (
        "procura o CPF antes, na transação do lote; CPF repetido no pacote é recusado"
    ),
    "app/whatsapp/dispatcher.py::_marcar_enviado::mensagem_fila": _GERADO + " (wamid devolvido pela Meta)",
    "app/whatsapp/optin_manager.py::_gravar_optin::wapp_optin": (
        "procura o registro do número antes, na transação de quem chama"
    ),
}

_SO_O_IN_MUDA = "o f-string só monta a lista do IN"

# Item 1.40: SQL de escrita montado em tempo de execução (f-string, + ou .format) também diz o motivo.
_MONTADAS = {
    "app/repositories/mensageria.py::marcar_recebidas_lidas": "grava só lida_em; " + _SO_O_IN_MUDA,
    "app/repositories/mensageria.py::vincular_enviadas_sem_pessoa": (
        "grava só pessoa_id, sem índice UNIQUE em mensagem_fila; " + _SO_O_IN_MUDA
    ),
    "app/repositories/mensageria.py::vincular_recebidas_sem_pessoa": (
        "grava só pessoa_id, sem índice UNIQUE em wapp_mensagens_recebidas; " + _SO_O_IN_MUDA
    ),
    "app/repositories/pessoas_mesclagem.py::apagar_nao_duplicidades_da_pessoa": "DELETE não grava valor",
    "app/repositories/pessoas_mesclagem.py::gravar_pessoa_mantida": (
        "cpf é o único campo UNIQUE: sai do cadastro absorvido antes (limpar_cpf) e CPFs diferentes são "
        "recusados, na transação da mesclagem"
    ),
    "app/repositories/pessoas_mesclagem.py::trocar_dono": (
        "wapp_optin.pessoa_id é a única coluna UNIQUE movida: o consentimento repetido do mesmo número é "
        "apagado antes (_descartar_consentimentos_repetidos), na transação da mesclagem"
    ),
    "app/whatsapp/optin_manager.py::_gravar_optin": (
        "grava só optin, origem, datas e ip_origem, fora do índice UNIQUE; " + _SO_O_IN_MUDA
    ),
    "app/whatsapp/optin_manager.py::registrar_optout": (
        "grava só optin e os dados da revogação, fora do índice UNIQUE; " + _SO_O_IN_MUDA
    ),
}


def _colunas_unicas(conn):
    colunas = {}
    for tabela in [linha[0] for linha in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
        da_tabela = {linha[1] for linha in conn.execute(f"PRAGMA table_info('{tabela}')")}
        for indice in conn.execute(f"PRAGMA index_list('{tabela}')"):
            if not indice[2]:
                continue
            nomes = {linha[2] for linha in conn.execute(f"PRAGMA index_info('{indice[1]}')")}
            if indice[4]:
                sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (indice[1],)).fetchone()[0]
                nomes |= set(re.findall(r"\w+", sql.split("WHERE", 1)[1])) & da_tabela
            colunas.setdefault(tabela, set()).update(nomes)
    return colunas


def _escritas(colunas):
    achadas = set()
    for arquivo in sorted((_RAIZ / "app").rglob("*.py")):
        caminho = arquivo.relative_to(_RAIZ).as_posix()
        for funcao in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for no in ast.walk(funcao):
                if not (isinstance(no, ast.Constant) and isinstance(no.value, str)):
                    continue
                encontrada = _ESCRITA.search(no.value)
                if not encontrada or _SEM_ERRO_DE_UNICIDADE.search(no.value):
                    continue
                tabela = encontrada.group(2).lower()
                trecho = encontrada.group(3)
                if encontrada.group(1).upper() == "UPDATE":
                    trecho = re.split(r"\bWHERE\b", trecho, flags=re.IGNORECASE)[0]
                if any(re.search(rf"\b{coluna}\b", trecho) for coluna in colunas.get(tabela, ())):
                    achadas.add(f"{caminho}::{funcao.name}::{tabela}")
    return achadas


def _texto_fixo_da_montagem(no):
    if isinstance(no, ast.JoinedStr):
        return "".join(parte.value for parte in no.values if isinstance(parte, ast.Constant))
    if isinstance(no, ast.BinOp) and isinstance(no.op, (ast.Add, ast.Mod)):
        fixos = [lado.value for lado in (no.left, no.right) if isinstance(lado, ast.Constant)]
        return fixos[0] if len(fixos) == 1 and isinstance(fixos[0], str) else ""
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr == "format":
        modelo = no.func.value
        return modelo.value if isinstance(modelo, ast.Constant) and isinstance(modelo.value, str) else ""
    return ""


def _montadas():
    achadas = set()
    for arquivo in sorted((_RAIZ / "app").rglob("*.py")):
        caminho = arquivo.relative_to(_RAIZ).as_posix()
        for funcao in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if any(_ESCRITA_MONTADA.search(_texto_fixo_da_montagem(no)) for no in ast.walk(funcao)):
                achadas.add(f"{caminho}::{funcao.name}")
    return achadas


def test_toda_escrita_em_coluna_unica_tem_o_motivo(db_conn):
    achadas = _escritas(_colunas_unicas(db_conn))
    assert sorted(achadas - set(_COBERTURA)) == []


def test_motivo_sem_escrita_sai_da_tabela(db_conn):
    achadas = _escritas(_colunas_unicas(db_conn))
    assert sorted(set(_COBERTURA) - achadas) == []


def test_toda_escrita_montada_tem_o_motivo():
    assert sorted(_montadas() - set(_MONTADAS)) == []


def test_motivo_de_escrita_montada_sem_escrita_sai_da_tabela():
    assert sorted(set(_MONTADAS) - _montadas()) == []
