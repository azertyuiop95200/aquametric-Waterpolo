"""P2-390 : colonne équipe écrite avec des noms qui ne sont pas ceux saisis pour le match : le refus disait seulement
« equipe doit être A ou B », sans dire que c'était le NOM qui ne correspondait pas. Rien n'est deviné."""
from analytics.app_bridge import merge_csv_files, team_aliases

CSV = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n1,7:00,Lyon,5,tir,but\n1,6:00,Nice,4,tir,but\n1,5:00,,4,tir,but\n'


def _errors(aliases):
    return merge_csv_files([('a.csv', CSV)], aliases=aliases)[2]


def test_unmatched_team_name_is_named_in_the_refusal():
    errors = _errors(team_aliases('Marseille', 'Toulouse'))
    assert any('équipe « Lyon » : ni A / B ni le nom exact' in e for e in errors)
    assert any('équipe « Nice » : ni A / B ni le nom exact' in e for e in errors)
    assert not any('« Lyon »' in e and 'ligne 4' in e for e in errors)  # case vide : message d'origine


def test_matching_names_are_still_translated():
    text, _, errors, _ = merge_csv_files([('a.csv', CSV)], aliases=team_aliases('Lyon', 'Nice'))
    assert len(text.strip().splitlines()) == 3  # en-tête + 2 lignes nommées and not any('Lyon' in e or 'Nice' in e for e in errors)
