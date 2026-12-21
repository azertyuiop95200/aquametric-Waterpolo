"""Import : fichiers Excel « Texte Unicode » (UTF-16, tabulations) et copier-coller de tableur (P2-48)."""
from analytics import box_score
from analytics.app_bridge import _decode, merge_csv_files, sniff_delimiter


def test_tab_separated_events_are_read():
    text = "periode\tchrono\tequipe\tjoueur\ttype\tissue\tnote\n1\t7:30\tA\t4\ttir\tbut\tlob, côté droit\n"
    _, parsed, errors, _ = merge_csv_files([("copie.txt", text)])
    assert not errors, errors
    assert parsed[0]['joueur'] == '4' and parsed[0]['issue'] == 'but'


def test_excel_unicode_text_utf16_is_decoded():
    text = "Quarter\tClock\tTeam\tCap\tAction\tResult\r\n1\t7:30\tA\t4\tshot\tgoal\r\n2\t5:00\tB\t7\tshot\tsaved\r\n"
    raw = text.encode('utf-16')  # BOM + UTF-16 LE, comme Excel
    assert _decode(raw) == text
    _, parsed, errors, _ = merge_csv_files([("excel.txt", raw)])
    assert not errors, errors
    assert [(e['periode'], e['equipe'], e['issue']) for e in parsed] == [(1, 'A', 'but'), (2, 'B', 'arret')]


def test_utf16_without_bom_is_decoded():
    text = "periode;chrono;equipe;type;issue\n1;7:00;A;tir;but\n"
    assert _decode(text.encode('utf-16-le')) == text


def test_delimiter_choice_keeps_previous_behaviour():
    assert sniff_delimiter("a;b;c\n1,5;2;3") == ';'
    assert sniff_delimiter("a,b,c\n") == ','
    assert sniff_delimiter("a\tb\tc\n") == '\t'
    assert sniff_delimiter("seule\n") == ','
    assert sniff_delimiter("﻿a;b\n") == ';'


def test_tab_separated_box_score_is_detected_and_parsed():
    text = "Team\tCap\tName\tGoals\tShots\nA\t4\tMartin\t3\t5\n"
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([("feuille.txt", text)])
    assert not errors, errors
    assert rows and rows[0]['buts'] == 3


def test_title_lines_before_header_are_skipped_with_true_line_numbers():
    # P2-49 : export qui commence par un titre, une date et une ligne vide.
    text = ("Feuille de match;;;;\nGranville - Nice;28/11/2026;;;\n;;;;\n"
            "periode;chrono;equipe;type;issue\n1;7:00;A;tir;but\n1;6:00;B;tir;nimporte\n")
    _, parsed, errors, _ = merge_csv_files([("export.csv", text)])
    assert len(parsed) == 1
    assert errors and errors[0].startswith("export.csv, ligne 6")


def test_no_header_anywhere_still_reports_missing_columns():
    text = "titre\nautre\n1;7:00;A;tir;but\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not parsed and "colonnes obligatoires absentes" in errors[0]


def test_box_score_with_title_lines_is_detected_with_true_line_numbers():
    text = ("Championnat Élite – J8;;;;\nGranville - Nice;;;;\nTeam;Cap;Name;Goals;Shots\n"
            "A;4;Martin;3;5\nZ;7;Petit;1;2\n")
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([("officielle.csv", text)])
    assert len(rows) == 1 and rows[0]['buts'] == 3
    assert errors and errors[0].startswith("officielle.csv, ligne 5")
    # Un journal d'événements précédé d'un titre n'est jamais pris pour une feuille de totaux.
    assert not box_score.is_box_score("Titre;;\nperiode;chrono;equipe;type;joueur;buts\n")


def test_box_score_cap_written_with_leading_zero_matches_events():
    rows, errors = box_score.parse_files([("f.csv", "Team;Cap;Goals\nA;04;2\nB;N°7;1\n")])
    assert not errors and [r['joueur'] for r in rows] == ['4', '7']
