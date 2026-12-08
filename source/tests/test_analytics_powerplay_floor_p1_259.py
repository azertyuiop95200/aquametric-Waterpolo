"""P1-259 : occasions de supériorité relevées au nombre de buts (exclusions adverses non codées).

Avant, 2 buts en supériorité pour 1 exclusion codée donnaient « 2/2 · 100 % » : le dénominateur relevé est un
plancher, le pourcentage réel est inconnu (≤ 100 %). Le rapport affiche « 2/≥2 · % non mesuré »."""
from analytics.cli import generate_report
from tests.test_analytics_powerplay import CSV


def test_report_tiles_and_key_points():
    html, err = generate_report(CSV, team_names=('Nice', 'Lille'))
    assert not err
    assert '2/≥2 · % non mesuré (exclusions non codées)' in html  # supériorité Lille + infériorité Nice (0/≥2)
    assert '0/≥2 · % non mesuré' in html
    assert '2/2 · 100 %' not in html
    assert '2 supériorités sur au moins 2 (exclusions non toutes codées, % non mesuré)' in html
    assert '0/1 supériorités (0 %)' in html  # Nice : 1 exclusion codée, aucun but -> mesuré


def test_complete_coding_unchanged():
    csv = CSV + "1,3:00,A,3,exclusion,,\n"  # 2e exclusion de A codée : 2 buts / 2 occasions mesurés
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'))
    assert '2/2 · 100 %' in html and '% non mesuré' not in html
