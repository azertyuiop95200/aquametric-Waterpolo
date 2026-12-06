"""P3-22 : messages « à vérifier » accordés au nombre (plus de « action(s) codée(s) »)."""
from analytics.consistency import _pl


def test_agreement_helper_singular_for_zero_and_one():
    assert _pl(0, 'action codée', 'actions codées') == 'action codée'
    assert _pl(1, 'action codée', 'actions codées') == 'action codée'
    assert _pl(2, 'action codée', 'actions codées') == 'actions codées'


def test_no_parenthesised_plural_left_in_converted_messages():
    import inspect
    from analytics import consistency
    src = inspect.getsource(consistency)
    for old in ('faute(s) codée(s) commise(s)', 'action(s) peut-être codée(s)', "action(s) d'une joueuse pendant",
                'action(s) codée(s) après sa 3e'):
        assert old not in src, old


def test_no_parenthesised_plural_left_in_any_consistency_message():
    import inspect
    from analytics import consistency
    lines = [l for l in inspect.getsource(consistency).splitlines() if '(s)' in l]
    assert all('"""' in l for l in lines), lines  # seule la docstring de _pl cite l'ancienne forme
