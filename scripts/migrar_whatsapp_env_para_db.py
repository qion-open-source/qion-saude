#!/usr/bin/env python3
"""
Migração única de dados: credenciais WhatsApp de .env → usuario_whatsapp_config.

Contexto: até a migration 051 (multiusuário), o QiON lia as credenciais
WhatsApp Business (QUION_WAPP_TOKEN, QUION_WAPP_PHONE_ID, etc.) direto do
.env. A partir deste lote, a fonte de verdade passa a ser a tabela
usuario_whatsapp_config, vinculada ao usuário com papel='administrador'.

Este script roda uma única vez, no deploy deste lote, para quem já tinha
WhatsApp configurado via .env — sem ele, a instalação perderia a integração
até reconfigurar manualmente pela UI (/identity/configuracoes/whatsapp).

Uso:
  python scripts/migrar_whatsapp_env_para_db.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import get_connection
from app.repositories import identity as repo_identity
from app.services import whatsapp_config as svc_wapp_config
from app.settings import settings


def main() -> int:
    if not (settings.wapp_token and settings.wapp_phone_id):
        print("Nenhuma credencial WhatsApp encontrada em .env — nada a migrar.")
        return 0

    conn = get_connection()
    try:
        admin = conn.execute("SELECT id, email FROM usuarios WHERE papel = 'administrador' LIMIT 1").fetchone()
        if not admin:
            print("Nenhum usuário administrador encontrado — rode /identity/setup primeiro.", file=sys.stderr)
            return 1

        existente = repo_identity.buscar_usuario_por_id(admin["id"], conn)
        if existente is None:
            print(f"Administrador id={admin['id']} não encontrado.", file=sys.stderr)
            return 1

        ja_configurado = conn.execute(
            "SELECT 1 FROM usuario_whatsapp_config WHERE usuario_id = ?", (admin["id"],)
        ).fetchone()
        if ja_configurado:
            print(f"usuario_whatsapp_config já existe para o administrador (id={admin['id']}) — nada a fazer.")
            return 0

        svc_wapp_config.salvar(
            admin["id"],
            {
                "wapp_token": settings.wapp_token,
                "wapp_phone_id": settings.wapp_phone_id,
                "wapp_waba_id": settings.wapp_waba_id,
                "wapp_verify_token": settings.wapp_verify_token,
                "wapp_webhook_secret": settings.wapp_webhook_secret,
            },
            conn,
        )
        print(f"Credenciais migradas para usuario_whatsapp_config (administrador: {admin['email']}).")
        print("Remova QUION_WAPP_* do .env manualmente quando confirmar que está tudo funcionando.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
