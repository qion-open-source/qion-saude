from app.routers import _lista_retorno as lista_retorno


def test_url_lista_modelo_sem_ret_page_so_ancora():
    url = lista_retorno.url_lista_modelo("/x/", 0, 20, "linha-7", q="abc")

    assert url == "/x/?ok=1&_anchor=linha-7"


def test_url_lista_modelo_com_ret_page_e_filtros():
    url = lista_retorno.url_lista_modelo("/x/", 2, 20, "linha-7", q="a b", vazio="")

    assert url == "/x/?ok=1&page=2&page_size=20&q=a%20b&_anchor=linha-7"


def test_qs_reabrir_formulario_sem_ret_page_vazio():
    assert lista_retorno.qs_reabrir_formulario(0, 20, q="abc") == ""


def test_qs_reabrir_formulario_com_ret_page_e_filtros():
    qs = lista_retorno.qs_reabrir_formulario(3, 40, q="a b", categoria_id="1", orgao_regulador="")

    assert qs == "&ret_page=3&ret_page_size=40&ret_q=a%20b&ret_categoria_id=1"
