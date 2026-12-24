import sqlite3
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app.repositories import identity as repo_identity
from app.repositories import pessoas as repo_pessoas
from app.schemas.identity_usuarios import TornarUsuarioCreate
from app.schemas.pessoas import validar_cpf
from app.services import auditoria
from app.services._validacao_utils import mensagem_validacao
from app.services.implantacao import parser
from app.services.importacao_lote import LinhaErro
from app.services.pessoas import normalizar_nome

CABECALHO = ["usuario_id_legado", "nome_completo", "email", "cpf"]
_PAPEL = "profissional"
_NOVO = "novo"
_NOVO_PESSOA_EXISTENTE = "novo (pessoa já cadastrada)"
EXISTENTE = "existente"
_SEM_ADMINISTRADOR = "Nenhum administrador ativo: faça o /identity/setup antes de criar os profissionais."


@dataclass
class Linha:
    numero: int
    chave: str
    nome: str
    email: str
    cpf: str | None
    situacao: str = ""
    usuario_id: int | None = None
    pessoa_id: int | None = None


def _validar_email(valor: str) -> str:
    try:
        return TornarUsuarioCreate(email=valor).email
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None


def _texto(erro: LinhaErro) -> str:
    return f"linha {erro.numero}: {erro.campo}: {erro.motivo}"


def _repetido(vistos: dict[str, int], valor: str, numero: int, campo: str) -> LinhaErro | None:
    if valor in vistos:
        return LinhaErro(numero, campo, f"repetido (linha {vistos[valor]})")
    vistos[valor] = numero
    return None


def ler_lista(caminho: Path) -> tuple[list[Linha], list[str]]:
    if not caminho.is_file():
        raise parser.ErroArquivoPacote(f"{caminho.name}: arquivo não encontrado no pacote.")
    linhas, erros = ler_conteudo(caminho.name, caminho.read_bytes())
    textos = [_texto(erro) for erro in erros]
    if not linhas and not textos:
        textos.append("lista sem profissionais")
    return linhas, textos


def ler_conteudo(nome_arquivo: str, conteudo: bytes) -> tuple[list[Linha], list[LinhaErro]]:
    linhas: list[Linha] = []
    erros: list[LinhaErro] = []
    vistos: dict[str, dict[str, int]] = {"usuario_id_legado": {}, "email": {}, "cpf": {}}
    for numero, bruta in parser.ler_csv_conteudo(nome_arquivo, conteudo, CABECALHO):
        erros_linha: list[LinhaErro] = []
        chave = bruta["usuario_id_legado"].strip()
        nome = normalizar_nome(bruta["nome_completo"])
        if not chave:
            erros_linha.append(LinhaErro(numero, "usuario_id_legado", "campo obrigatório ausente"))
        if not nome:
            erros_linha.append(LinhaErro(numero, "nome_completo", "campo obrigatório ausente"))
        try:
            email = _validar_email(bruta["email"])
        except ValueError as e:
            email = ""
            erros_linha.append(LinhaErro(numero, "email", str(e)))
        cpf = None
        if bruta["cpf"].strip():
            try:
                cpf = validar_cpf(bruta["cpf"])
            except ValueError as e:
                erros_linha.append(LinhaErro(numero, "cpf", str(e)))
        for campo, valor in (("usuario_id_legado", chave), ("email", email), ("cpf", cpf)):
            if valor:
                erro = _repetido(vistos[campo], valor, numero, campo)
                if erro:
                    erros_linha.append(erro)
        if erros_linha:
            erros.extend(erros_linha)
            continue
        linhas.append(Linha(numero, chave, nome, email, cpf))
    return linhas, erros


def planejar(linhas: list[Linha], conn: sqlite3.Connection) -> list[str]:
    return [_texto(erro) for erro in conferir_no_banco(linhas, conn)]


def conferir_no_banco(linhas: list[Linha], conn: sqlite3.Connection) -> list[LinhaErro]:
    erros: list[LinhaErro] = []
    for linha in linhas:
        usuario = repo_identity.buscar_usuario_por_email(linha.email, conn)
        if usuario is not None:
            if not usuario["ativo"]:
                erros.append(
                    LinhaErro(
                        linha.numero,
                        "email",
                        "usuário já cadastrado e inativo; reative em /identity/usuarios antes de rodar de novo",
                    )
                )
                continue
            linha.situacao, linha.usuario_id = EXISTENTE, usuario["id"]
            continue
        linha.situacao = _NOVO
        if linha.cpf is None:
            continue
        # Mesma busca do loader_pessoas.py: o pacote vincula a pessoa existente pelo CPF.
        pessoa = conn.execute("SELECT id FROM pessoas WHERE cpf = ?", (linha.cpf,)).fetchone()
        if pessoa is None:
            continue
        if repo_identity.buscar_usuario_por_pessoa_id(pessoa["id"], conn) is not None:
            erros.append(LinhaErro(linha.numero, "cpf", "já pertence a um usuário com outro e-mail"))
            continue
        linha.situacao, linha.pessoa_id = _NOVO_PESSOA_EXISTENTE, pessoa["id"]
    return erros


def executar(linhas: list[Linha], conn: sqlite3.Connection, ator_id: int | None = None, origem: str = "ui") -> None:
    pelo_administrador = ator_id is None
    if pelo_administrador and repo_identity.buscar_id_administrador_ativo(conn) is None:
        raise ValueError(_SEM_ADMINISTRADOR)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if pelo_administrador:
            # Item 1.20: outro pedido pode ter desativado o administrador depois da leitura de cima.
            ator_id = repo_identity.buscar_id_administrador_ativo(conn)
            if ator_id is None:
                raise ValueError(_SEM_ADMINISTRADOR)
        for linha in linhas:
            if linha.situacao == EXISTENTE:
                continue
            if linha.pessoa_id is None:
                dados = {"nome_completo": linha.nome, "cpf": linha.cpf, "email": linha.email}
                linha.pessoa_id = repo_pessoas.criar_pessoa(dados, conn)
                pessoa = dict(repo_pessoas.buscar_pessoa_por_id(linha.pessoa_id, conn))
                auditoria.registrar(conn, ator_id, "CREATE", "pessoas", linha.pessoa_id, depois=pessoa, origem=origem)
            senha_hash = repo_identity.hash_bcrypt_inutilizavel()
            linha.usuario_id = repo_identity.criar_usuario_para_pessoa(
                linha.pessoa_id, linha.email, senha_hash, _PAPEL, conn
            )
            usuario = dict(repo_identity.buscar_usuario_com_papel_por_id(linha.usuario_id, conn))
            auditoria.registrar(conn, ator_id, "CREATE", "usuarios", linha.usuario_id, depois=usuario, origem=origem)
            linha.situacao = linha.situacao.replace(_NOVO, "criado", 1)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("E-mail ou CPF cadastrado por outra pessoa durante a execução; rode de novo.") from e
    except Exception:
        conn.rollback()
        raise
