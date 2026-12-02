"""Import : en-têtes d'autres outils / langues traduits sans ambiguïté (P2-22)."""
from analytics.app_bridge import merge_csv_files


def test_english_headers_and_accents_are_translated():
    text = "Quarter;Clock;Team;Cap;Action;Result;Game situation;Assist\n1;7:30;A;4;shot;goal;6v5;9\n2;5:00;B;7;shot;saved;;\n"
    _, parsed, errors, _ = merge_csv_files([("export.csv", text)])
    assert not errors, errors
    assert [(e['periode'], e['type'], e['issue'], e['situation'], e['joueur2']) for e in parsed][0] == \
        (1, 'tir', 'but', 'superiorite', '9')
    accents = "Période,Chrono,Équipe,Joueuse,Type,Résultat\n1,7:00,A,4,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([("fr.csv", accents)])
    assert not errors and parsed[0]['joueur'] == '4' and parsed[0]['issue'] == 'but'


def test_ambiguous_time_header_is_refused_not_guessed():
    text = "period,time,team,action\n1,3:00,A,shot\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not parsed and any("chrono" in e for e in errors)


def test_native_column_wins_over_synonym():
    text = "periode,chrono,equipe,type,action\n1,7:00,A,tir,goal\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    # « action » n'écrase pas la colonne « type » déjà présente ; issue vide = tir sans issue -> rejet listé
    assert not parsed and errors
