"""P1-1413 : chrono exporté d'Excel en fraction de journée (« 0.003472222 » = 5:00) : refusé avec la lecture probable,
jamais lu comme 0,003 s (action placée à la dernière seconde de la période sans un mot)."""
import pytest

from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.events import parse_clock


def test_parse_clock_refuses_excel_fraction_with_probable_reading():
    with pytest.raises(ValueError) as exc:
        parse_clock('0.005208333')
    assert "heure d'Excel" in str(exc.value) and '7:30' in str(exc.value)
    with pytest.raises(ValueError) as exc:
        parse_clock('0,3125')  # « 7:30 » saisi, compté par Excel en heures:minutes, virgule décimale française
    assert '7:30' in str(exc.value)
    # Valeurs de tableau réelles inchangées : secondes, dixièmes, centièmes, m:ss.
    assert parse_clock('0.5') == 0.5 and parse_clock('0.05') == 0.05 and parse_clock('12.345') == 12.345
    assert parse_clock('7:30') == 450 and parse_clock('0:05.3') == 5.3 and parse_clock('300') == 300


def test_import_rejects_the_row_instead_of_placing_it_at_the_last_second():
    text = ("Période,Chrono,Équipe,Bonnet,Action,Résultat\n"
            "1,7:30,Lille,7,Tir,But\n"
            "2,0.003472222,Nice,3,Tir,But\n")
    csv_text, parsed, errors, _ = merge_csv_files([('stats.csv', text)], aliases=team_aliases('Lille', 'Nice'))
    assert len(parsed) == 1
    assert len(errors) == 1 and 'ligne 3' in errors[0] and "heure d'Excel" in errors[0] and '5:00' in errors[0]
    assert '0.003472222' not in csv_text


def test_elapsed_column_says_excel_fraction():
    text = ("Période,Temps écoulé,Équipe,Bonnet,Action,Résultat\n"
            "1,0:30,Lille,7,Tir,But\n"
            "1,0.000694444,Nice,3,Tir,But\n")
    _, parsed, errors, _ = merge_csv_files([('stats.csv', text)], aliases=team_aliases('Lille', 'Nice'))
    assert len(parsed) == 1
    assert len(errors) == 1 and 'temps écoulé' in errors[0] and "heure d'Excel" in errors[0] and '1:00' in errors[0]


def test_video_column_excel_fraction_refused_with_probable_reading():
    text = ("Période,Chrono,Équipe,Bonnet,Action,Résultat,video_s\n"
            "1,7:30,Lille,7,Tir,But,0.045405093\n"
            "1,7:00,Lille,7,Tir,But,95.5\n"
            "1,6:30,Lille,7,Tir,But,0.5\n")
    csv_text, parsed, errors, _ = merge_csv_files([('stats.csv', text)], aliases=team_aliases('Lille', 'Nice'))
    assert len(parsed) == 2 and ',95.5,' in csv_text and ',0.5,' in csv_text
    assert len(errors) == 1 and 'video_s' in errors[0] and "heure d'Excel" in errors[0] and '1:05:23' in errors[0]
