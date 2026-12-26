"""P2-1267 : colonne équipe d'un fichier de stats écrite avec un sigle de club (« LILLE UC », « Lille Université Club »)
pour un match saisi « Lille » : chaque ligne de Lille était refusée (« ni A / B ni le nom exact ») alors que « GRANVILLE WP »
était lu — import déséquilibré (score 0–1 au lieu de 3–1). Ces sigles sont désormais des mots génériques ; une case
ambiguë (même ville des deux côtés) ou un mot distinctif en trop reste refusé, jamais deviné."""
import pytest

from analytics.app_bridge import merge_csv_files, short_team_name, team_aliases

H = 'periode,chrono,equipe,bonnet,action,resultat\n'


@pytest.mark.parametrize('value, side', [('LILLE UC', 'A'), ('Lille Université Club', 'A'), ('Lille université', 'A'),
                                         ('ASPTT Lille', 'A'), ('ES Granville', 'B'), ('GRANVILLE WP', 'B')])
def test_acronym_read(value, side):
    assert short_team_name(value, team_aliases('Lille', 'Granville')) == side


def test_ambiguous_or_distinctive_extra_refused():
    assert short_team_name('Lille UC', team_aliases('Lille', 'Lille Métropole')) is None  # « Lille » des deux côtés
    assert short_team_name('Lille Roubaix', team_aliases('Lille', 'Granville')) is None   # mot distinctif en trop
    assert short_team_name('UC', team_aliases('Lille', 'Granville')) is None
    assert short_team_name('Lille 2 UC', team_aliases('Lille', 'Granville')) is None     # réserve


def test_score_from_file_with_acronyms():
    csv = H + ('1,7:40,LILLE UC,5,tir,but\n1,7:10,GRANVILLE WP,9,tir,arret\n1,6:00,GRANVILLE WP,4,tir,but\n'
               '2,5:00,LILLE UC,3,tir,but\n2,3:00,LILLE UC,7,tir,but\n')
    text, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=team_aliases('Lille', 'Granville'))
    assert errors == []
    assert [line.split(',')[2] for line in text.strip().splitlines()[1:]] == ['A', 'B', 'B', 'A', 'A']


@pytest.mark.parametrize('value, side', [('Lille U.C.', 'A'), ('Lille Univ. Club', 'A'), ('Granville W.P.', 'B')])
def test_dotted_acronyms_read(value, side):
    assert short_team_name(value, team_aliases('Lille', 'Granville')) == side


def test_punctuation_only_differences_read():
    al = team_aliases("Pays d'Aix Natation", 'CN Marseille')
    assert short_team_name('PAYS D AIX', al) == 'A' and short_team_name('C.N. Marseille', al) == 'B'
    assert short_team_name('Aix', al) is None and short_team_name('L.U.C.', team_aliases('Lille', 'Granville')) is None
    assert short_team_name('C.N. Marseille', team_aliases('CN Marseille', 'CN Marseille')) is None  # même nom des deux côtés
