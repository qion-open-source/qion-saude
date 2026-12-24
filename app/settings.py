import os
from pathlib import Path

from dotenv import load_dotenv

from app.sync.paths_frozen import raiz_projeto

load_dotenv(Path(__file__).parent.parent / ".env")


def _ler_versao_instalada() -> str:
    try:
        return (raiz_projeto() / "version.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return "desconhecida"


class Settings:
    host: str = os.getenv("QUION_HOST", "127.0.0.1")
    port: int = int(os.getenv("QUION_PORT", "8000"))
    public_base_url: str = os.getenv("QUION_PUBLIC_BASE_URL", "").rstrip("/")
    timeout_fase1: int = int(os.getenv("QUION_TIMEOUT_FASE1", "60"))
    timeout_fase2: int = int(os.getenv("QUION_TIMEOUT_FASE2", "120"))
    contact_email: str = os.getenv("QUION_CONTACT_EMAIL", "")
    admin_secret: str = os.getenv("QUION_ADMIN_SECRET", "")
    primeiro_acesso_hash: str = os.getenv("QUION_PRIMEIRO_ACESSO_HASH", "").strip().lower()
    wapp_token: str = os.getenv("QUION_WAPP_TOKEN", "")
    wapp_phone_id: str = os.getenv("QUION_WAPP_PHONE_ID", "")
    wapp_verify_token: str = os.getenv("QUION_WAPP_VERIFY_TOKEN", "")
    wapp_webhook_secret: str = os.getenv("QUION_WAPP_WEBHOOK_SECRET", "")
    wapp_waba_id: str = os.getenv("QUION_WAPP_WABA_ID", "")
    wapp_fernet_key: str = os.getenv("QUION_WAPP_FERNET_KEY", "")
    pagamentos_fernet_key: str = os.getenv("QUION_PAGAMENTOS_FERNET_KEY", "")
    cobranca_habilitada: bool = os.getenv("QUION_COBRANCA_HABILITADA", "false").lower() == "true"
    email_fernet_key: str = os.getenv("QUION_EMAIL_FERNET_KEY", "")
    session_ttl_horas: int = int(os.getenv("QUION_SESSION_TTL_HORAS", "8"))
    secure_cookies: bool = os.getenv("QUION_SECURE_COOKIES", "false").lower() == "true"
    icp_fernet_key: str = os.getenv("QUION_ICP_FERNET_KEY", "")
    tsa_url: str = os.getenv("QUION_TSA_URL", "http://timestamp.iti.gov.br/")
    icp_trust_bundle_path: str = os.getenv("QUION_ICP_TRUST_BUNDLE_PATH", "")
    versao: str = _ler_versao_instalada()
    testing: bool = os.getenv("QUION_TESTING", "false").lower() == "true"
    implantacao_suporte_email: str = os.getenv("QUION_IMPLANTACAO_SUPORTE_EMAIL", "")
    marca_nome: str = os.getenv("QUION_MARCA_NOME", "")
    suporte_nome: str = os.getenv("QUION_SUPORTE_NOME", "")
    marca_dir: str = os.getenv("QUION_MARCA_DIR", "").strip()
    codigo_fonte_url: str = os.getenv("QUION_CODIGO_FONTE_URL", "")


settings = Settings()
