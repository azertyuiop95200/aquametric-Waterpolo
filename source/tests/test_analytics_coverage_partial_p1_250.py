"""P1-250 : couverture des 12 familles alignée sur le rapport pour les codages partiels : feuille de buteuses ->
tirs « Partiel », arrêts « Non mesuré » ; codage d'une seule équipe -> aucune famille « Mesuré »."""
from analytics import advanced
from analytics import events as ev
from analytics.app_bridge import coding_summary

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y\n'


def _status(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return {r['famille']: r['statut'] for r in advanced.coverage(rows)}


def test_scorers_sheet_shots_partial_and_saves_unknown():
    st = _status('1,7:00,A,3,tir,but,,5,10\n1,6:00,B,5,tir,but,,6,10\n')
    assert st['Buts et score'] == 'Mesuré'
    assert st['Tirs, cadrage, conversion'] == 'Partiel'
    assert st['Gardiennes, arrêts, relances'] == 'Non mesuré'


def test_full_shots_unchanged():
    # P1-304 : relances des deux gardiennes (une seule -> « – » chez l'autre, P1-300 -> famille « Partiel »).
    st = _status('1,7:00,A,3,tir,but,,5,10\n1,6:00,B,5,tir,arret,,6,10\n1,5:00,A,4,relance,reussie,,,\n'
                 '1,4:00,B,1,relance,reussie,,,\n')
    assert st['Buts et score'] == 'Mesuré' and st['Gardiennes, arrêts, relances'] == 'Mesuré'


def test_one_team_coding_has_no_measured_family():
    lines = ''.join(f"{1 + i // 6},{7 - i % 6}:00,A,{2 + i % 9},{'tir' if i % 3 else 'exclusion'},"
                    f"{('but', 'arret')[i % 2] if i % 3 else ''},,,\n" for i in range(24))
    st = _status(lines)
    assert 'Mesuré' not in st.values(), st
    assert st['Buts et score'] == 'Partiel'
    s = coding_summary(HEAD + lines)
    assert s['measured'] == 0 and s['partial'] >= 3
    row = next(r for r in s['coverage'] if r['famille'] == 'Buts et score')
    assert 'équipe adverse' in row['prerequis']
