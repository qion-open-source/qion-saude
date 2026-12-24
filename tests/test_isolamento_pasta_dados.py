from app.sync import paths_frozen


def test_pasta_quion_em_teste_fica_fora_do_repositorio():
    pasta = paths_frozen.pasta_quion().resolve()
    raiz = paths_frozen.raiz_projeto().resolve()
    assert pasta != raiz and raiz not in pasta.parents


def test_pasta_quion_comeca_vazia_em_cada_teste():
    pasta = paths_frozen.pasta_quion()
    assert not any(pasta.iterdir())
