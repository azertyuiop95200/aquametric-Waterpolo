"""P1-1342 : colonne équipe écrite avec le code de diffusion à 3 lettres (« GRA », « LIL », « MAR ») pour un match saisi
« Granville – Lille » : chaque ligne était refusée. Lu seulement dans la COLONNE ÉQUIPE, en majuscules, quand ce sont les 3
premières lettres d'un mot distinctif du nom d'UNE seule équipe et le début d'aucun mot de l'autre."""
import pytest

from analytics.app_bridge import merge_csv_files, team_acronym, team_aliases

H = 'periode,chrono,equipe,bonnet,action,resultat\n'
SHORT = team_aliases('Granville', 'Lille')


@pytest.mark.parametrize('value, side', [('GRA', 'A'), ('LIL', 'B')])
def test_three_letter_code_in_team_column(value, side):
    assert team_acronym(value, SHORT, prefix=True) == side


def test_never_outside_team_column_nor_ambiguous():
    assert team_acronym('GRA', SHORT) is None  # nom de fichier, bouton, case de type : inchangé
    assert team_acronym('Gra', SHORT, prefix=True) is None  # pas en majuscules
    assert team_acronym('GRAN', SHORT, prefix=True) is None  # 4 lettres : pas un code de diffusion
    assert team_acronym('GRA', team_aliases('Granville', 'Grasse'), prefix=True) is None  # début commun
    assert team_acronym('LIL', team_aliases('Lille', 'Lille Metropole'), prefix=True) is None
    assert team_acronym('CLU', team_aliases('Club Granville', 'Lille'), prefix=True) is None  # mot générique
    assert team_acronym('PER', team_aliases('Perpignan', 'Lille'), prefix=True) is None  # mot courant d'un fichier
    al = team_aliases('Cercle des Nageurs de Marseille', 'Granville')
    assert team_acronym('MAR', al, prefix=True) == 'A' and team_acronym('CNM', al, prefix=True) == 'A'


def test_score_from_file_with_three_letter_codes():
    csv = H + '1,7:40,GRA,5,tir,but\n1,7:10,LIL,9,tir,arret\n1,6:00,LIL,4,tir,but\n2,5:00,GRA,3,tir,but\n'
    text, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=SHORT)
    assert errors == []
    assert [line.split(',')[2] for line in text.strip().splitlines()[1:]] == ['A', 'B', 'B', 'A']


def test_ambiguous_code_still_refused():
    csv = H + '1,7:40,GRA,5,tir,but\n1,7:10,LIL,9,tir,but\n'
    _, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=team_aliases('Granville', 'Grasse'))
    assert errors
