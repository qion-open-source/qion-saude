"""
QiON — Cliente mínimo da API REST v2 da Vultr (https://api.vultr.com/v2), usado pelos scripts de
provisionamento e prova em deploy/. Cada chamada recebe a chave de API já decifrada em memória pelo
chamador (deploy/contas_provedor.py); nenhuma função deste módulo grava a chave em log ou exceção.
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx

_VULTR_API_BASE = "https://api.vultr.com/v2"
_ENDPOINTS_PADRAO = ("/instances", "/ssh-keys", "/plans", "/snapshots")
_HORAS_POR_MES = 672

# Ordem por proximidade geográfica do Brasil (decisão de Augusto, 29/09/2026): São Paulo, Santiago, Miami.
# Não é latência medida; todas ficam mais perto que Nova York (DigitalOcean).
REGIOES_PREFERIDAS = ("sao", "scl", "mia")
RAM_MINIMA_MB = 2048
TIPOS_PLANO_ACEITOS = ("vc2", "vhf", "vhp")

# Só GET é repetido (item 19.34): POST/DELETE nunca, para não criar nem apagar duas vezes.
_TENTATIVAS_GET = 3
_ESPERA_BASE_S = 2
_TENTATIVAS_LOCALIZAR = 3
_ESPERA_LOCALIZAR_S = 10


class VultrError(Exception):
    pass


def _cabecalhos(chave: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {chave}"}


def _tratar_erro(resp: httpx.Response, metodo: str, endpoint: str) -> None:
    if resp.status_code == 403:
        raise VultrError(f"API key da Vultr sem permissão para {metodo} {endpoint}.")
    if resp.status_code >= 400:
        try:
            corpo = resp.json()
        except ValueError:
            corpo = {}
        raise VultrError(f"Vultr {metodo} {endpoint} falhou (status {resp.status_code}): {corpo.get('error', corpo)}")


def _esperar(segundos: float) -> None:
    time.sleep(segundos)


def _get(chave: str, endpoint: str, params: dict | None = None) -> httpx.Response:
    tentativa = 1
    while True:
        try:
            return httpx.get(f"{_VULTR_API_BASE}{endpoint}", headers=_cabecalhos(chave), params=params, timeout=30)
        except httpx.TransportError as exc:
            if tentativa >= _TENTATIVAS_GET:
                raise VultrError(
                    f"Vultr GET {endpoint} falhou após {_TENTATIVAS_GET} tentativas: {type(exc).__name__}"
                ) from None
        except httpx.HTTPError as exc:
            raise VultrError(f"Vultr GET {endpoint} falhou: {type(exc).__name__}") from None
        _esperar(_ESPERA_BASE_S * 2 ** (tentativa - 1))
        tentativa += 1


def _sem_repetir(metodo: str, endpoint: str, chamada) -> httpx.Response:
    try:
        return chamada()
    except httpx.HTTPError as exc:
        raise VultrError(f"Vultr {metodo} {endpoint} falhou: {type(exc).__name__}") from None


def verificar_permissoes(chave: str, endpoints: tuple[str, ...] = _ENDPOINTS_PADRAO) -> dict[str, int]:
    status: dict[str, int] = {}
    for endpoint in endpoints:
        resp = _get(chave, endpoint)
        status[endpoint] = resp.status_code
    return status


def listar_instancias(chave: str) -> list[dict]:
    instancias: list[dict] = []
    cursor = ""
    while True:
        params = {"cursor": cursor} if cursor else {}
        resp = _get(chave, "/instances", params)
        _tratar_erro(resp, "GET", "/instances")
        dados = resp.json()
        instancias.extend(dados.get("instances", []))
        cursor = ((dados.get("meta") or {}).get("links") or {}).get("next") or ""
        if not cursor:
            break
    return instancias


def resolver_chave_ssh(chave: str, nome: str, caminho_publica) -> str:
    cursor = ""
    while True:
        params = {"cursor": cursor} if cursor else {}
        resp = _get(chave, "/ssh-keys", params)
        _tratar_erro(resp, "GET", "/ssh-keys")
        dados = resp.json()
        for item in dados.get("ssh_keys", []):
            if item.get("name") == nome:
                return item["id"]
        cursor = ((dados.get("meta") or {}).get("links") or {}).get("next") or ""
        if not cursor:
            break

    caminho = Path(caminho_publica)
    if not caminho.is_file():
        raise VultrError(f"Chave pública não encontrada: {caminho}")
    conteudo = caminho.read_text(encoding="utf-8").strip()
    resp = _sem_repetir(
        "POST",
        "/ssh-keys",
        lambda: httpx.post(
            f"{_VULTR_API_BASE}/ssh-keys",
            headers=_cabecalhos(chave),
            json={"name": nome, "ssh_key": conteudo},
            timeout=30,
        ),
    )
    _tratar_erro(resp, "POST", "/ssh-keys")
    return resp.json()["ssh_key"]["id"]


def listar_planos(chave: str) -> list[dict]:
    planos: list[dict] = []
    cursor = ""
    while True:
        params = {"per_page": 500, "cursor": cursor} if cursor else {"per_page": 500}
        resp = _get(chave, "/plans", params)
        _tratar_erro(resp, "GET", "/plans")
        dados = resp.json()
        planos.extend(dados.get("plans", []))
        cursor = ((dados.get("meta") or {}).get("links") or {}).get("next") or ""
        if not cursor:
            break
    return planos


def plano_por_id(planos: list[dict], plano_id: str) -> dict:
    for item in planos:
        if item.get("id") == plano_id:
            return item
    raise VultrError(f"Plano não encontrado: {plano_id}")


def preco_hora(plano: dict) -> float:
    return plano["monthly_cost"] / _HORAS_POR_MES


def preco_hora_plano(chave: str, plano: str) -> float:
    return preco_hora(plano_por_id(listar_planos(chave), plano))


def planos_disponiveis(chave: str, regiao: str) -> set[str]:
    resp = _get(chave, f"/regions/{regiao}/availability")
    _tratar_erro(resp, "GET", f"/regions/{regiao}/availability")
    return set(resp.json().get("available_plans", []))


def escolher_plano(
    chave: str, regioes: tuple[str, ...] = REGIOES_PREFERIDAS, planos: list[dict] | None = None
) -> tuple[str, dict]:
    if planos is None:
        planos = listar_planos(chave)
    aceitos = [
        p
        for p in planos
        if p.get("type") in TIPOS_PLANO_ACEITOS
        and (p.get("ram") or 0) >= RAM_MINIMA_MB
        and p.get("monthly_cost") is not None
    ]
    disponiveis_por_regiao: dict[str, set[str]] = {}

    def _disponiveis(regiao: str) -> set[str]:
        if regiao not in disponiveis_por_regiao:
            disponiveis_por_regiao[regiao] = planos_disponiveis(chave, regiao)
        return disponiveis_por_regiao[regiao]

    # 1ª passada: exatamente a RAM mínima, na ordem das regiões (decisão de Augusto, 01/10/2026).
    for regiao in regioes:
        candidatos = [p for p in aceitos if p["ram"] == RAM_MINIMA_MB and p.get("id") in _disponiveis(regiao)]
        if candidatos:
            return regiao, min(candidatos, key=lambda p: (p["monthly_cost"], p["id"]))
    # 2ª passada: nenhuma região tem a RAM mínima — menor RAM acima dela, de novo na ordem das regiões.
    for regiao in regioes:
        candidatos = [p for p in aceitos if p["ram"] > RAM_MINIMA_MB and p.get("id") in _disponiveis(regiao)]
        if candidatos:
            return regiao, min(candidatos, key=lambda p: (p["ram"], p["monthly_cost"], p["id"]))
    raise VultrError(f"Nenhum plano com RAM >= {RAM_MINIMA_MB} MB disponível nas regiões {', '.join(regioes)}.")


def resolver_regiao_plano(chave: str, regiao: str, plano: str, planos: list[dict] | None = None) -> tuple[str, str]:
    if plano and not regiao:
        raise VultrError(f"--tamanho {plano!r} exige --regiao.")
    if regiao and plano:
        disponiveis = planos_disponiveis(chave, regiao)
        if plano not in disponiveis:
            raise VultrError(f"Plano {plano!r} não disponível na região {regiao!r}.")
        return regiao, plano
    if regiao:
        regiao_escolhida, plano_escolhido = escolher_plano(chave, regioes=(regiao,), planos=planos)
        return regiao_escolhida, plano_escolhido["id"]
    regiao_escolhida, plano_escolhido = escolher_plano(chave, planos=planos)
    return regiao_escolhida, plano_escolhido["id"]


def criar_instancia(
    chave: str,
    *,
    nome: str,
    regiao: str,
    plano: str,
    ssh_key_id: str,
    user_data_b64: str,
    snapshot_id: str | None = None,
    os_id: int = 1743,
) -> str:
    corpo = {
        "region": regiao,
        "plan": plano,
        "label": nome,
        "hostname": nome,
        "sshkey_id": [ssh_key_id],
        "user_data": user_data_b64,
        "backups": "disabled",
    }
    if snapshot_id:
        corpo["snapshot_id"] = snapshot_id
    else:
        corpo["os_id"] = os_id
    try:
        resp = httpx.post(f"{_VULTR_API_BASE}/instances", headers=_cabecalhos(chave), json=corpo, timeout=30)
    except httpx.TransportError as exc:
        return _localizar_instancia_criada(chave, nome, type(exc).__name__)
    except httpx.HTTPError as exc:
        raise VultrError(f"Vultr POST /instances falhou: {type(exc).__name__}") from None
    _tratar_erro(resp, "POST", "/instances")
    return resp.json()["instance"]["id"]


def _localizar_instancia_criada(chave: str, nome: str, erro: str) -> str:
    # POST sem resposta pode ter criado a instância: procura pelo label em vez de repetir o POST.
    for tentativa in range(_TENTATIVAS_LOCALIZAR):
        if tentativa:
            _esperar(_ESPERA_LOCALIZAR_S)
        achadas = [item for item in listar_instancias(chave) if item.get("label") == nome]
        if len(achadas) == 1:
            return achadas[0]["id"]
        if len(achadas) > 1:
            raise VultrError(f"POST /instances sem resposta ({erro}) e {len(achadas)} instâncias com label {nome!r}.")
    raise VultrError(
        f"POST /instances sem resposta ({erro}) e nenhuma instância com label {nome!r} localizada; "
        "conferir a conta antes de repetir (possível RECURSO ÓRFÃO)."
    )


def aguardar_instancia(
    chave: str,
    instance_id: str,
    tentativas: int = 30,
    intervalo_s: int = 15,
    dormir=time.sleep,
) -> str:
    for _ in range(tentativas):
        resp = _get(chave, f"/instances/{instance_id}")
        _tratar_erro(resp, "GET", f"/instances/{instance_id}")
        instancia = resp.json()["instance"]
        main_ip = instancia.get("main_ip")
        if (
            instancia.get("status") == "active"
            and instancia.get("power_status") == "running"
            and main_ip
            not in (
                None,
                "0.0.0.0",
            )
        ):
            return main_ip
        dormir(intervalo_s)
    raise VultrError(f"Instância {instance_id} não ficou pronta (active/running/main_ip) a tempo.")


def destruir_instancia(chave: str, instance_id: str) -> bool:
    resp = _sem_repetir(
        "DELETE",
        f"/instances/{instance_id}",
        lambda: httpx.delete(f"{_VULTR_API_BASE}/instances/{instance_id}", headers=_cabecalhos(chave), timeout=30),
    )
    if resp.status_code not in (202, 204, 404):
        _tratar_erro(resp, "DELETE", f"/instances/{instance_id}")
    confirmacao = _get(chave, f"/instances/{instance_id}")
    return confirmacao.status_code == 404
