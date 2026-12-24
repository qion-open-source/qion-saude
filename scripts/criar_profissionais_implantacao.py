#!/usr/bin/env python3
"""
Cria os usuários dos profissionais do sistema legado antes do DE-PARA da importação
(docs/runbook_importacao_legado.md, seções 3 a 5). Vale para a instância temporária de teste e
para a produção, com a mesma lista.

Lista: CSV UTF-8 separado por ponto e vírgula, cabeçalho usuario_id_legado;nome_completo;email;cpf
(cpf pode ficar vazio). usuario_id_legado é a chave que o pacote usa nos arquivos 04, 08 e 10.
Cada usuário nasce ativo, com papel profissional, sem senha utilizável e com troca de senha
obrigatória, como o botão "Tornar usuário". O script não envia mensagem nem e-mail; o acesso sai
depois pelo botão "Enviar código de verificação" na tela do usuário.

Sem --executar, só confere a lista contra o banco e mostra o que faria. Qualquer erro na lista
para tudo antes de gravar. Rodar de novo com a mesma lista não duplica: e-mail já cadastrado e
ativo aparece como existente.

Uso (no servidor, em /opt/qion):
  sudo -u qion venv/bin/python scripts/criar_profissionais_implantacao.py --lista <csv>
  sudo -u qion venv/bin/python scripts/criar_profissionais_implantacao.py --lista <csv> --executar
"""

import argparse
import sys
from pathlib import Path

_PROJ_DIR = Path(__file__).parent.parent
if str(_PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(_PROJ_DIR))


def main(argv: list[str] | None = None) -> int:
    argumentos = argparse.ArgumentParser(description="Cria os usuários dos profissionais do legado")
    argumentos.add_argument("--lista", required=True, type=Path, help="CSV usuario_id_legado;nome_completo;email;cpf")
    argumentos.add_argument("--executar", action="store_true", help="Grava no banco (sem ela, só simula)")
    args = argumentos.parse_args(argv)

    # app.settings carrega o .env (QUION_DATA_DIR) antes de app.database fixar o caminho do banco.
    import app.settings  # noqa: F401
    from app import database
    from app.services.implantacao import criacao_profissionais as svc
    from app.services.implantacao import parser

    if not args.lista.is_file():
        print(f"ERRO: lista não encontrada: {args.lista}")
        return 1
    try:
        linhas, erros = svc.ler_lista(args.lista)
    except parser.ErroArquivoPacote as e:
        print(f"ERRO: {e}")
        return 1

    conn = database.get_connection()
    try:
        erros += svc.planejar(linhas, conn)
        if erros:
            for erro in erros:
                print(f"ERRO: {erro}")
            print(f"Nada foi gravado: {len(erros)} erro(s) na lista.")
            return 1
        if args.executar:
            try:
                svc.executar(linhas, conn)
            except ValueError as e:
                print(f"ERRO: {e}")
                print("Nada foi gravado.")
                return 1
    finally:
        conn.close()

    print("Modo: --executar (gravado)" if args.executar else "Modo: simulação (nada foi gravado)")
    print("usuario_id_legado;usuario_id_qion;email;situacao")
    for linha in linhas:
        print(f"{linha.chave};{linha.usuario_id or '-'};{linha.email};{linha.situacao}")
    existentes = sum(1 for linha in linhas if linha.situacao == "existente")
    print(f"Total: {len(linhas)} (novos: {len(linhas) - existentes}, já existentes: {existentes})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
