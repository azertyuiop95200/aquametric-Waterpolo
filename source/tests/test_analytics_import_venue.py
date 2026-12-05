"""Import : colonne equipe « Home / Away » traduite seulement quand l'utilisateur dit où jouait son équipe (P2-90)."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, parse_venue, team_aliases

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,Home,5,tir,but\n1,6:00,Away,3,tir,but\n"
       "1,5:00,Away,3,tir,arret\n")


def _score(parsed):
    return {T: sum(1 for e in parsed if e['equipe'] == T and e['issue'] == 'but') for T in 'AB'}


def test_home_away_without_venue_is_rejected_with_explanation():
    _, parsed, errors, _ = merge_csv_files([("m.csv", CSV)], aliases=team_aliases('Granville', 'Nice'))
    assert parsed == []
    assert len(errors) == 3
    assert all("domicile ou à l'extérieur" in e and 'jamais deviné' in e for e in errors)


def test_home_away_translated_when_our_team_was_home():
    _, parsed, errors, _ = merge_csv_files([("m.csv", CSV)], aliases=team_aliases('Granville', 'Nice', 'domicile'))
    assert not errors
    assert _score(parsed) == {'A': 1, 'B': 1}
    assert [e['equipe'] for e in parsed] == ['A', 'B', 'B']


def test_home_away_translated_when_our_team_was_away():
    _, parsed, errors, _ = merge_csv_files([("m.csv", CSV)], aliases=team_aliases('Granville', 'Nice', 'exterieur'))
    assert not errors
    assert [e['equipe'] for e in parsed] == ['B', 'A', 'A']


def test_french_and_spanish_venue_words_and_exact_names_keep_priority():
    text = ("periode,chrono,equipe,type,issue\n1,7:00,Domicile,tir,but\n1,6:00,Extérieur,tir,but\n"
            "1,5:00,Visiteurs,tir,but\n1,4:00,Local,tir,but\n1,3:00,Visitante,tir,but\n1,2:00,Nice,tir,but\n")
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)], aliases=team_aliases('Granville', 'Nice', 'exterieur'))
    assert not errors
    assert [e['equipe'] for e in parsed] == ['B', 'A', 'A', 'B', 'A', 'B']


def test_letters_a_b_are_never_remapped_by_venue():
    text = "periode,chrono,equipe,type,issue\n1,7:00,A,tir,but\n1,6:00,b,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)], aliases=team_aliases('', '', 'exterieur'))
    assert not errors and [e['equipe'] for e in parsed] == ['A', 'B']


def test_parse_venue():
    assert parse_venue('') == '' and parse_venue('inconnu') == ''
    assert parse_venue('Domicile') == 'domicile' and parse_venue('home') == 'domicile'
    assert parse_venue('Extérieur') == 'exterieur' and parse_venue('away') == 'exterieur'
    with pytest.raises(ValueError):
        parse_venue('neutre')


def test_box_score_home_away_team_column_follows_venue():
    sheet = "equipe,joueur,buts,tirs\nHome,4,2,3\nAway,7,1,4\n"
    rows, errors = box_score.parse_files([("feuille.csv", sheet)], team_aliases('', '', 'exterieur'))
    assert not errors, errors
    assert {(r['equipe'], r['joueur'], r['buts']) for r in rows} == {('B', '4', 2), ('A', '7', 1)}
