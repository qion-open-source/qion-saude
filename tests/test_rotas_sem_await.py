import scripts.check_backend_conformance as cbc


# Item 24.95: rota que não usa await nasce def (docs/padroes_canonicos.md §6). A regra é a BR17 de
# scripts/check_backend_conformance.py; este teste a roda sobre app/.
def test_app_nao_tem_rota_async_sem_await():
    cbc.violations.clear()
    try:
        cbc.check_br17()
        assert cbc.violations["BR17"] == []
    finally:
        cbc.violations.clear()
