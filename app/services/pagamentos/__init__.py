from app.services.pagamentos.asaas import AsaasGateway
from app.services.pagamentos.exceptions import CredencialAusenteError


def obter_gateway_da_credencial(credencial: dict) -> AsaasGateway:
    # A conta é a da credencial recebida (a do emissor da cobrança), nunca "a ativa agora"; chega já decifrada.
    if credencial.get("provedor") != "asaas":
        raise CredencialAusenteError("Empresa de pagamento sem adaptador no sistema.")
    if not credencial.get("api_key"):
        raise CredencialAusenteError("A credencial está sem chave de API. Troque a chave e tente outra vez.")
    return AsaasGateway(
        api_key=credencial["api_key"],
        webhook_token=credencial.get("webhook_token") or "",
        ambiente=credencial.get("ambiente") or "producao",
    )
