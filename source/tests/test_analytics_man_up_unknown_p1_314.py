"""P1-314 : tirs codés avec situation, mais aucune exclusion ni possession 6c5 codée : les occasions de supériorité /
infériorité ne sont pas relevées. Avant, « supériorité 0/0 · – » et « Sup. 0/0 » par période étaient affirmés
(l'autre équipe, avec un but « superiorite », affichait « 1/≥1 ») et la famille restait « Mesuré »."""
import re

from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
NO_EXCL = ('1,7:00,A,4,tir,but,jeu_place\n1,6:00,B,5,tir,arret,contre_attaque\n'
           '2,5:00,A,6,tir,hors_cadre,jeu_place\n3,4:00,B,5,tir,but,superiorite\n')
WITH_EXCL = NO_EXCL + '2,4:00,B,3,exclusion,,\n'


def _text(body):
    html, err = generate_report(HEAD + body, team_names=('Nice', 'Lille'))
    assert not err
    return html, ' '.join(re.sub(r'<[^>]+>', ' ', html).split())


def test_no_exclusion_coded_opportunities_not_measured():
    rows, err = load_events(HEAD + NO_EXCL)
    assert not err
    S = compute(rows)
    assert S['occasions_surnombre_inconnues'] is True
    for T in ('A', 'B'):
        X = S['equipes'][T]
        assert X['sup_occasions_plancher'] and X['sup_pct'] is None
        assert all(r['sup_occasions_plancher'] for r in X['par_periode'].values())
    html, t = _text(NO_EXCL)
    assert 'Nice — supériorité 0/– · occasions non mesurées (exclusions non codées)' in t
    assert 'Nice — supériorité 0/0' not in t and 'infériorité défendue 0/0' not in t
    assert 'Lille — supériorité 1/≥1' in t
    per = html[html.index('id="periodes"'):]
    per = per[:per.index('</section>')]
    assert '<td>0/–</td>' in per
    # colonne Sup. (8e cellule) : jamais « 0/0 » ; la colonne Arrêts peut l'être (aucun tir cadré adverse : vrai 0/0)
    for row in re.findall(r'<tr><td>(?:P\d)</td>(.*?)</tr>', per):
        assert re.findall(r'<td[^>]*>(.*?)</td>', row)[6] != '0/0'
    assert 'des buts ou tirs codés « superiorite » dépassent les exclusions codées' in t  # message P1-283 conservé


def test_coverage_says_exclusions_needed_without_any_man_up_situation():
    body = NO_EXCL.replace('superiorite', 'jeu_place')
    _, t = _text(body)
    assert ('Supériorité, infériorité, transitions ◐ Partiel Exclusions ou possessions 6c5 (aucune codée : occasions '
            'de supériorité / infériorité non relevées)') in t


def test_exclusion_coded_keeps_measured_opportunities():
    rows, _ = load_events(HEAD + WITH_EXCL)
    S = compute(rows)
    assert S['occasions_surnombre_inconnues'] is False
    A = S['equipes']['A']
    assert A['sup_occasions'] == 1 and not A['sup_occasions_plancher'] and A['sup_pct'] == 0
    _, t = _text(WITH_EXCL)
    assert 'Nice — supériorité 0/1' in t and 'occasions non mesurées' not in t


def test_csv_export_leaves_zero_floor_empty():
    from analytics import stats_export
    rows, _ = load_events(HEAD + NO_EXCL)
    S = compute(rows)
    lines = {l.split(',')[0]: l.split(',')[1:] for l in stats_export.teams_csv(S).splitlines()}
    assert lines['Supériorités (occasions)'] == ['', '≥1']
    assert lines['Infériorités (occasions)'] == ['≥1', '']
