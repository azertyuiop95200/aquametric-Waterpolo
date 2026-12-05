"""P1-147 / P2-109 : feuille de totaux au format World Aquatics (sportresult) — sprints « gagnés/disputés », bloc
« Personal Fouls » (types d'exclusion CP FP DS M6 CS DE, P = faute de penalty, EX = exclusion définitive S/N)."""
from analytics import box_score
from analytics.app_bridge import IGNORED_PREFIX

WA = ("USA\n"
      "No.,Name,Goals/Shots,%,A,C,TO,ST,RB,BL,SP,CP,FP,DS,M6,CS,DE,P,EX\n"
      "1,Anna,0/0,,,,,,,,,,,,,,,,\n"
      "4,Bea,2/5,40,1/2,1/3,1,2,3,0,2/3,1,1,,,1,,1,\n"
      "7,Clo,1/1,100,1/1,,,,,,0/1,2,,1,,,,,S\n")


def test_world_aquatics_sheet_sprints_and_personal_fouls_are_read():
    ignored = []
    rows, errors = box_score.parse_files([("usa.csv", WA)], aliases={'usa': 'A'}, ignored=ignored)
    assert not errors, errors
    by = {r['joueur']: r for r in rows}
    # Sprints « 2/3 » = 2 gagnés (avant : la ligne entière était rejetée).
    assert by['4']['sprints'] == 2 and by['7']['sprints'] == 0
    # Exclusions commises = somme des types ; « P » = penalty concédé ; « EX » (S/N) jamais lu comme un nombre.
    assert by['4']['exclusions'] == 3 and by['4']['penalties_concedes'] == 1
    assert by['7']['exclusions'] == 3 and 'penalties_concedes' not in by['7']
    assert 'exclusions' not in by['1'] and 'sprints' not in by['1']   # cases vides : non renseignées, pas 0
    assert by['4']['buts'] == 2 and by['4']['tirs'] == 5 and by['4']['pertes'] == 1 and by['4']['interceptions'] == 2
    assert len(ignored) == 1 and ignored[0].startswith(f"{IGNORED_PREFIX} — usa.csv")
    assert '« EX (exclusion définitive S/N, pas le total des exclusions) »' in ignored[0], ignored
    assert '« CP »' not in ignored[0] and '« P »' not in ignored[0]


def test_sprints_won_above_contested_is_refused():
    rows, errors = box_score.parse_files([("A.csv", "Cap,G,SP\n3,1,4/2\n5,0,1/2\n")])
    assert [r['joueur'] for r in rows] == ['5'] and rows[0]['sprints'] == 1
    assert len(errors) == 1 and 'sprints « 4/2 »' in errors[0]


def test_explicit_exclusion_column_wins_and_lone_p_column_is_not_guessed():
    # Colonne d'exclusions explicite : les types ne sont pas additionnés une seconde fois.
    rows, errors = box_score.parse_files([("A.csv", "Cap,G,Excl,CP,FP\n3,1,2,1,1\n")])
    assert not errors and rows[0]['exclusions'] == 2
    # « P » seul (sans bloc World Aquatics) : sens inconnu, jamais lu comme penalty.
    ignored = []
    rows, errors = box_score.parse_files([("A.csv", "Cap,G,P\n3,1,4\n")], ignored=ignored)
    assert not errors and 'penalties_concedes' not in rows[0] and '« P »' in ignored[0]


def test_invalid_exclusion_type_cell_is_reported():
    rows, errors = box_score.parse_files([("A.csv", "Cap,G,CP,FP\n3,1,x,1\n")])
    assert rows == [] and "type d'exclusion « x »" in errors[0]


SIT = ("USA\n"
       "No.,Name,Goals/Shots,A,C,D,X,6m,PS,CA,TO,CP,FP\n"
       "4,Bea,3/6,1/2,,,1/2,,1/1,0/1,1,1,\n"
       "5,Eva,1/2,,,,2/2,,,,,,\n"
       "6,Ida,0/1,,,,,,,,,,\n")


def test_world_aquatics_situation_columns_p2_111():
    ignored = []
    rows, errors = box_score.parse_files([("usa.csv", SIT)], aliases={'usa': 'A'}, ignored=ignored)
    by = {r['joueur']: r for r in rows}
    assert by['4']['buts_sup'] == 1 and by['4']['tirs_sup'] == 2 and by['4']['buts_pen'] == 1
    assert by['4']['tirs_pen'] == 1 and by['4']['buts_ca'] == 0 and by['4']['tirs_ca'] == 1
    assert 'buts_sup' not in by['6']                                   # case vide : non fournie, pas 0
    assert '5' not in by and len(errors) == 1 and 'supériorité' in errors[0]   # 2 buts en sup. pour 1 au total
    assert '« X »' not in ignored[0] and '« A »' in ignored[0] and '« 6m »' in ignored[0]
    # Aller-retour du stockage (to_csv / from_csv) et totaux d'équipe.
    again = box_score.from_csv(box_score.to_csv(rows))
    assert again == rows
    assert box_score.team_totals(rows)['A']['buts_sup'] == 1
    assert 'Buts sup.' in box_score.render_html(rows, {'A': 'USA', 'B': 'X'})


def test_lone_x_column_outside_world_aquatics_sheet_is_not_read():
    ignored = []
    rows, errors = box_score.parse_files([("A.csv", "Cap,G,X\n3,1,1/1\n")], ignored=ignored)
    assert not errors and 'buts_sup' not in rows[0] and '« X »' in ignored[0]
