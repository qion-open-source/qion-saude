from app.settings import _ler_versao_instalada


def test_ler_versao_instalada_remove_bom_utf8(tmp_path, monkeypatch):
    import app.settings as settings_module

    (tmp_path / "version.txt").write_bytes("1.27.0".encode("utf-8-sig"))
    monkeypatch.setattr(settings_module, "raiz_projeto", lambda: tmp_path)

    versao = _ler_versao_instalada()

    assert versao == "1.27.0"
    assert "﻿" not in versao


def test_ler_versao_instalada_ausente_retorna_desconhecida(tmp_path, monkeypatch):
    import app.settings as settings_module

    monkeypatch.setattr(settings_module, "raiz_projeto", lambda: tmp_path)

    versao = _ler_versao_instalada()

    assert versao == "desconhecida"


def test_settings_sem_tunnel_enabled():
    from app.settings import settings

    assert not hasattr(settings, "tunnel_enabled")
