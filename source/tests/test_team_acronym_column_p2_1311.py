"""P2-1311 : colonne équipe écrite avec le SIGLE du club (« LUC », « GWP », « CNM ») pour un match saisi avec le nom complet
(« Lille Université Club – Granville Water Polo ») : chaque ligne était refusée (« ni A / B ni le nom exact »). Lu seulement
quand le sigle est exactement l'initiale de chaque mot du nom complet d'UNE équipe ; jamais deviné sinon."""
import pytest

from analytics.app_bridge import merge_csv_files, team_acronym, team_aliases

H = 'periode,chrono,equipe,bonnet,action,resultat\n'
FULL = team_aliases('Lille Université Club', 'Granville Water Polo')


@pytest.mark.parametrize('value, side', [('LUC', 'A'), ('L.U.C.', 'A'), ('L. U. C.', 'A'), ('GWP', 'B'), ('G.W.P', 'B')])
def test_acronym_of_full_name_read(value, side):
    assert team_acronym(value, FULL) == side


def test_linking_words_skipped():
    al = team_aliases('Cercle des Nageurs de Marseille', "Pays d'Aix Natation")
    assert team_acronym('CNM', al) == 'A' and team_acronym('PAN', al) == 'B'


@pytest.mark.parametrize('value', ['luc', 'Luc', 'L U C', 'LUCX', 'LU', 'GW P', 'L2C'])
def test_not_an_acronym_refused(value):
    assert team_acronym(value, FULL) is None


def test_never_guessed_without_full_name_or_when_ambiguous():
    assert team_acronym('LUC', team_aliases('Lille', 'Granville')) is None  # aucun nom complet
    assert team_acronym('LUC', team_aliases('Lille UC', 'Granville')) is None  # 2 mots seulement
    assert team_acronym('LUC', team_aliases('Lille Université Club', 'Lyon Union Club')) is None  # même sigle
    assert team_acronym('LUC', team_aliases('Lille Université Club', 'Luc Natation Plus')) is None  # mot de l'autre équipe
    assert team_acronym('LUC', {}) is None


def test_score_from_file_with_acronyms():
    csv = H + ('1,7:40,LUC,5,tir,but\n1,7:10,GWP,9,tir,arret\n1,6:00,GWP,4,tir,but\n'
               '2,5:00,LUC,3,tir,but\n2,3:00,L.U.C.,7,tir,but\n')
    text, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=FULL)
    assert errors == []
    assert [line.split(',')[2] for line in text.strip().splitlines()[1:]] == ['A', 'B', 'B', 'A', 'A']


def test_short_match_names_still_refuse_acronym():
    csv = H + '1,7:40,LUC,5,tir,but\n1,7:10,GWP,9,tir,but\n'
    _, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=team_aliases('Lille', 'Granville'))
    assert len(errors) == 2 and all('LUC' in e or 'GWP' in e for e in errors)


def test_box_score_team_column_with_acronyms():
    from analytics import box_score
    sheet = "equipe;bonnet;nom;buts;tirs\nLUC;7;Dupont;2;4\nLUC;9;Martin;1;3\nGWP;4;Roux;1;5\n"
    rows, errors = box_score.parse_files([("feuille.csv", sheet)], FULL)
    assert errors == []
    assert sorted((r['equipe'], r['joueur'], r['buts']) for r in rows) == [('A', '7', 2), ('A', '9', 1), ('B', '4', 1)]
    _, errors = box_score.parse_files([("feuille.csv", sheet)], team_aliases('Lille', 'Granville'))
    assert errors  # sans nom complet : refusé, jamais deviné


def test_refused_acronym_says_to_enter_full_club_name():
    csv = H + '1,7:40,LUC,5,tir,but\n'
    _, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=team_aliases('Lille', 'Granville'))
    assert len(errors) == 1 and 'sigle' in errors[0] and 'nom complet' in errors[0]
    _, _, errors, _ = merge_csv_files([('f.csv', H + '1,7:40,Lyon,5,tir,but\n')], aliases=team_aliases('Lille', 'Granville'))
    assert 'sigle' not in errors[0] and 'nom exact' in errors[0]
