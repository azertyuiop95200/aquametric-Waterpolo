"""P2-1317 : journal à UNE COLONNE PAR ÉQUIPE (P1-904) dont les en-têtes sont les SIGLES des clubs (« LUC ; GWP », « N° LUC ; N° GWP »)
pour un match saisi avec les noms complets : avant, « colonnes obligatoires absentes : equipe ». Jamais pour « Lille – Granville »."""
from analytics.app_bridge import merge_csv_files, team_aliases

FULL = team_aliases('Lille Université Club', 'Granville Water Polo')
SHORT = team_aliases('Lille', 'Granville')


def test_team_columns_named_with_acronyms():
    text = 'periode;chrono;LUC;GWP;action;resultat\n1;7:30;7;;tir;but\n1;7:00;;4;tir;arret\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=FULL)
    assert errors == []
    assert [(e['equipe'], e['joueur'], e['issue']) for e in parsed] == [('A', '7', 'but'), ('B', '4', 'arret')]
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=SHORT)
    assert not parsed and errors  # sans nom complet : jamais deviné


def test_official_sheet_cap_columns_with_acronyms():
    text = 'Temps;N° LUC;N° GWP;Action\n7:30;7;;But\n7:00;;4;Exclusion\n'
    _, parsed, errors, _ = merge_csv_files([('Q1.csv', text.encode())], aliases=FULL, time_column='restant')
    assert errors == []
    assert [(e['equipe'], e['joueur'], e['type']) for e in parsed] == [('A', '7', 'tir'), ('B', '4', 'exclusion')]
