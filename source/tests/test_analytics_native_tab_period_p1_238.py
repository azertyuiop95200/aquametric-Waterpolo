"""P1-238 : « TAB » dans la colonne periode du format natif (logiciel local, CLI) = séance de tirs au but.

Avant : ligne rejetée « periode illisible « TAB » (… TAB = tirs au but) » — le message annonçait pourtant que TAB
était compris, et la séance disparaissait du rapport. Comme à l'import de l'application : période interne 9,
situation tirs_au_but, chrono facultatif ; jamais comptée dans le score du match.
"""
from analytics.cli import generate_report
from analytics.events import SHOOTOUT, compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
MATCH = '1,7:00,A,5,tir,but,jeu_place\n2,6:00,B,4,tir,but,jeu_place\n'


def test_tab_rows_are_read_as_shootout():
    rows, err = load_events(HEAD + MATCH + 'TAB,,A,5,tir,but,\ntab,,B,4,tir,arret,\nShoot-out,0:00,A,3,tir,but,penalty\n')
    assert err == []
    so = [e for e in rows if e['situation'] == SHOOTOUT]
    assert len(so) == 3 and {e['periode'] for e in so} == {9}
    S = compute(rows)
    assert S['equipes']['A']['buts'] == 1 and S['equipes']['B']['buts'] == 1  # hors score du match


def test_tab_shootout_shown_in_report_not_rejected():
    html, ignored = generate_report(HEAD + MATCH + 'TAB,,A,5,tir,but,\nTAB,,B,4,tir,arret,\n')
    assert 'Tirs au but : 1/1' in html
    assert 'periode illisible' not in html


def test_other_unreadable_period_still_rejected():
    _, err = load_events(HEAD + 'X,7:00,A,5,tir,but,jeu_place\n')
    assert err and 'periode illisible' in err[0]
