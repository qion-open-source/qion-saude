import argparse
import datetime
import hashlib
import logging

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.name import _ASN1Type
from cryptography.x509.oid import NameOID

import scripts.icp_bundle as icp
import scripts.icp_schedule as sched

_URL_HEARTBEAT = "https://hc-ping.com/teste-19-46"
_RAIZES_VIGENTES = {
    "caa53fc6091c6951887c976e378f6ef89aa6377c55d97b6475422b71ed7e9b17": "Autoridade Certificadora Raiz Brasileira v5",
    "3bdb9b509352f1d3d71c2bf64d9a38a4e6cebda27809d77f7ac476cbde6e314a": "Autoridade Certificadora Raiz Brasileira v6",
    "5657e70580eb678983f3ed7dfce091d84cae6549389a47fccda8d0e4dc2cf576": "Autoridade Certificadora Raiz Brasileira v7",
    "6e0bff069a26994c15de2c4888cc54af84882e5495b7fbf66be9ccffec7489f6": "Autoridade Certificadora Raiz Brasileira v10",
    "1406710058180fa4081aab3f246f1702429c552a11fa3143b84c88cb3ab8e5e7": "Autoridade Certificadora Raiz Brasileira v11",
    "d8478e37ce19c690cf657381e68fe600e4e1a042536830f06847e03e554c4b01": "Autoridade Certificadora Raiz Brasileira v12",
}


def _nome(cn, tipo=_ASN1Type.UTF8String):
    return x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ICP-Brasil", _type=tipo),
            x509.NameAttribute(NameOID.COMMON_NAME, cn, _type=tipo),
        ]
    )


def _certificado(sujeito, emissor, chave_emissor, chave=None):
    chave = chave or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    agora = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(sujeito)
        .issuer_name(emissor)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1))
        .not_valid_after(agora + datetime.timedelta(days=3650))
        .sign(chave_emissor or chave, hashes.SHA256())
    )
    return cert, chave


def _raiz(cn):
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert, _ = _certificado(_nome(cn), _nome(cn), chave, chave)
    return cert, chave


def _impressao(cert):
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def _pem(certs):
    return b"".join(c.public_bytes(serialization.Encoding.PEM) for c in certs)


def _ns(pasta, saida):
    return argparse.Namespace(from_dir=str(pasta), from_archive=None, url=None, out=str(saida), skip_hash_check=True)


def _cadeias(tmp_path, monkeypatch):
    raiz, chave_raiz = _raiz("Raiz Fixada Teste")
    filha, _ = _certificado(_nome("AC Filha Teste"), _nome("Raiz Fixada Teste", _ASN1Type.PrintableString), chave_raiz)
    estranha, chave_estranha = _raiz("Raiz Estranha Teste")
    filha_estranha, _ = _certificado(_nome("AC Filha Estranha"), _nome("Raiz Estranha Teste"), chave_estranha)
    monkeypatch.setattr(icp, "_RAIZES_ICP", {_impressao(raiz): "Raiz Fixada Teste"}, raising=False)
    pasta = tmp_path / "certs"
    pasta.mkdir()
    (pasta / "cadeia.pem").write_bytes(_pem([raiz, filha, estranha, filha_estranha]))
    return pasta, {_impressao(raiz), _impressao(filha)}, _impressao(estranha)


def _impressoes_do_bundle(caminho):
    from app.services.icp_trust import carregar_certificados_pem

    return icp._fingerprint_set([x509.load_der_x509_certificate(d) for d in carregar_certificados_pem(caminho)])


def _heartbeat(tmp_path, monkeypatch):
    arquivo = tmp_path / "backup-heartbeat.url"
    arquivo.write_text(_URL_HEARTBEAT + "\n", encoding="utf-8")
    monkeypatch.setenv("QION_HEARTBEAT_ARQUIVO", str(arquivo))
    chamadas = []

    def _post(url, **kwargs):
        chamadas.append((url, kwargs.get("content", b"").decode("utf-8")))
        with httpx.Client(transport=httpx.MockTransport(lambda pedido: httpx.Response(200))) as cliente:
            return cliente.post(url, content=kwargs.get("content", b""))

    monkeypatch.setattr(httpx, "post", _post)
    return chamadas


def test_lista_tem_as_6_raizes_vigentes_do_iti():
    assert icp._RAIZES_ICP == _RAIZES_VIGENTES


def test_build_descarta_raiz_fora_da_lista_e_o_que_depende_dela(tmp_path, monkeypatch):
    pasta, esperadas, _ = _cadeias(tmp_path, monkeypatch)
    saida = tmp_path / "bundle.pem"
    assert icp.cmd_build(_ns(pasta, saida)) == 0
    assert _impressoes_do_bundle(saida) == esperadas


def test_intermediaria_so_entra_com_a_assinatura_da_raiz(tmp_path, monkeypatch):
    raiz, _ = _raiz("Raiz Fixada Teste")
    falsa, _ = _certificado(_nome("AC Falsa Teste"), _nome("Raiz Fixada Teste"), None)
    monkeypatch.setattr(icp, "_RAIZES_ICP", {_impressao(raiz): "Raiz Fixada Teste"}, raising=False)
    pasta = tmp_path / "certs"
    pasta.mkdir()
    (pasta / "cadeia.pem").write_bytes(_pem([raiz, falsa]))
    saida = tmp_path / "bundle.pem"
    assert icp.cmd_build(_ns(pasta, saida)) == 0
    assert _impressoes_do_bundle(saida) == {_impressao(raiz)}


def test_sem_raiz_da_lista_o_build_falha(tmp_path, monkeypatch):
    estranha, _ = _raiz("Raiz Estranha Teste")
    monkeypatch.setattr(icp, "_RAIZES_ICP", {}, raising=False)
    pasta = tmp_path / "certs"
    pasta.mkdir()
    (pasta / "raiz.pem").write_bytes(_pem([estranha]))
    saida = tmp_path / "bundle.pem"
    assert icp.cmd_build(_ns(pasta, saida)) == 1
    assert not saida.exists()


def test_deploy_com_raiz_fora_da_lista_avisa_pelo_heartbeat(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    pasta, esperadas, estranha = _cadeias(tmp_path, monkeypatch)
    chamadas = _heartbeat(tmp_path, monkeypatch)
    monkeypatch.setattr(icp, "_PROJ_DIR", tmp_path)
    saida = tmp_path / "bundle.pem"
    assert icp.cmd_deploy(_ns(pasta, saida)) == 0
    assert _impressoes_do_bundle(saida) == esperadas
    assert len(chamadas) == 1
    url, corpo = chamadas[0]
    assert url == _URL_HEARTBEAT + "/fail"
    assert corpo.startswith("ICP-Brasil: raiz fora da lista descartada: Raiz Estranha Teste")
    assert estranha[:16] in corpo
    assert _URL_HEARTBEAT not in caplog.text


def test_deploy_que_falha_avisa_pelo_heartbeat(tmp_path, monkeypatch):
    chamadas = _heartbeat(tmp_path, monkeypatch)
    monkeypatch.delenv("QUION_ICP_CHAIN_URL", raising=False)
    sem_fonte = argparse.Namespace(from_dir=None, from_archive=None, url=None, out=str(tmp_path / "b.pem"))
    assert icp.cmd_deploy(sem_fonte) == 1
    assert [url for url, _ in chamadas] == [_URL_HEARTBEAT + "/fail"]
    assert chamadas[0][1].startswith("ICP-Brasil: atualização da cadeia falhou: Nenhuma fonte especificada")


def test_validate_acusa_raiz_fora_da_lista(tmp_path, monkeypatch):
    estranha, _ = _raiz("Raiz Estranha Teste")
    monkeypatch.setattr(icp, "_RAIZES_ICP", {}, raising=False)
    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(_pem([estranha]))
    monkeypatch.setenv("QUION_ICP_TRUST_BUNDLE_PATH", str(bundle))
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    assert icp.cmd_validate(argparse.Namespace(cmd="validate")) == 1


def test_download_nao_desliga_a_conferencia_do_site(monkeypatch):
    chamadas = []

    def _get(url, **kwargs):
        chamadas.append(kwargs)
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] simulado")

    monkeypatch.setattr(httpx, "get", _get)
    with pytest.raises(httpx.ConnectError):
        icp._httpx_get_gov("https://acraiz.icpbrasil.gov.br/credenciadas/RAIZ/ICP-Brasilv12.crt", timeout=5)
    assert chamadas == [{"timeout": 5}]


def test_tarefa_mensal_roda_depois_do_backup_e_da_manutencao_mensal():
    assert sched._CRON_SCHEDULE == "0 5 1 * *"
