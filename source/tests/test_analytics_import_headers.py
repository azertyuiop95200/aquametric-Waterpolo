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


def test_period_labels_from_other_tools_are_translated():
    # P2-46 : « Q1 », « P2 », « 3rd », « 4e », « OT » -> 1, 2, 3, 4, 5 ; libellé ambigu (mi-temps) rejeté, pas deviné.
    text = ("Quarter,Clock,Team,Action,Result\nQ1,7:00,A,shot,goal\nP2,6:00,B,shot,goal\n3rd,5:00,A,shot,saved\n"
            "4e,4:00,B,shot,goal\nOT,2:00,A,shot,goal\n2e mi-temps,1:00,A,shot,goal\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert sorted(e['periode'] for e in parsed) == [1, 2, 3, 4, 5]
    assert len(errors) == 1 and 'ligne 7' in errors[0]


def test_clock_written_with_minute_marks_is_translated():
    # P2-47 : « 7'30 », « 6 min 15 », « 5m02s » -> m:ss ; « 7.30 » ambigu : ni 7:30 ni 7,3 s, ligne rejetée et listée.
    text = "periode,chrono,equipe,type,issue\n1,7'30,A,tir,but\n1,6 min 15,B,tir,but\n1,5m02s,A,tir,arret\n1,7.30,B,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert [e['chrono'] for e in parsed] == [450, 375, 302]
    assert len(errors) == 1 and 'ligne 5' in errors[0] and 'ambigu' in errors[0]


def test_more_vocabulary_from_other_tools_is_translated():
    # P2-50 : « goal » en type = tir réussi, pluriels d'export, fins de possession en anglais, remplacements.
    text = ("period,clock,team,cap,action,result\n"
            "1,7:00,A,4,Goal,\n"
            "1,6:30,B,7,Shots,Crossbar\n"
            "1,6:00,A,,possession,exclusion drawn\n"
            "1,5:30,B,,possession,shot clock violation\n"
            "1,5:00,A,9,Sub in,\n"
            "1,4:00,A,4,Shot,raté\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    got = [(e['type'], e['issue']) for e in parsed]
    assert got == [('tir', 'but'), ('tir', 'poteau'), ('possession', 'exclusion_obtenue'), ('possession', 'fin_30s'),
                   ('entree', '')]
    # « raté » reste ambigu (hors cadre ? arrêté ?) : rejeté et listé, jamais deviné.
    assert len(errors) == 1 and "ligne 7" in errors[0]


def test_cap_numbers_written_differently_are_one_player():
    # P1-50 : « #4 », « 04 », « N°4 » = bonnet 4 ; un nom reste un nom ; « 0 » reste « 0 » (signalé hors 1–14).
    from analytics.app_bridge import _cap_label
    assert [_cap_label(v) for v in ("#4", "04", "N°4", "No. 4", "Cap 4", " 4 ", "Martin", "", "0", "4b")] == \
        ["4", "4", "4", "4", "4", "4", "Martin", "", "0", "4B"]  # P2-783 : « 4b » = bonnet lettré « 4B », jamais « 4 »
    a = "periode,chrono,equipe,joueur,type,issue,joueur2\n1,7:00,A,#4,tir,but,07\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,arret\n"
    _, parsed, errors, _ = merge_csv_files([("outil1.csv", a), ("outil2.csv", b)])
    assert not errors and {e['joueur'] for e in parsed} == {'4'} and parsed[0]['joueur2'] == '7'


def test_elapsed_time_column_is_converted_to_remaining_clock():
    # P2-52 : temps écoulé dans la période -> chrono restant, selon la durée de période du match.
    text = ("period,elapsed,team,action,result\n"
            "1,0:30,A,shot,goal\n"
            "2,8:00,B,shot,saved\n"
            "3,9:10,A,shot,goal\n"
            "4,1.30,A,shot,goal\n")
    _, parsed, errors, _ = merge_csv_files([("e.csv", text)])
    assert [(e['periode'], e['chrono']) for e in parsed] == [(1, 450), (2, 0)]
    assert len(errors) == 2 and "ligne 4" in errors[0] and "hors de la période" in errors[0] and "ambigu" in errors[1]
    # Périodes de 7 min réglées pour le match : 9:10 reste hors période, 0:30 -> 6:30.
    _, parsed, _, _ = merge_csv_files([("e.csv", "period,elapsed,team,action,result\n1,0:30,A,shot,goal\n")], period_s=420)
    assert parsed[0]['chrono'] == 390
    # Une vraie colonne chrono prime : le temps écoulé est alors ignoré.
    _, parsed, _, _ = merge_csv_files([("c.csv", "periode,chrono,elapsed,equipe,type,issue\n1,7:00,0:30,A,tir,but\n")])
    assert parsed[0]['chrono'] == 420


def test_cap_column_wins_over_player_name_whatever_the_order():
    """P1-54 : « Player » (nom) avant « Cap » ne remplace plus le bonnet par le nom."""
    from analytics.app_bridge import merge_csv_files
    for text in ("Quarter,Clock,Team,Player,Cap,Action,Result\n1,7:00,A,Martin,5,shot,goal\n",
                 "Quarter,Clock,Team,Cap,Player,Action,Result\n1,7:00,A,5,Martin,shot,goal\n"):
        _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
        assert not errors and parsed[0]['joueur'] == '5'


def test_elapsed_time_with_hundredths_never_gives_sixty_seconds():
    """P1-110 : 1:00.03 écoulé (export au centième) donnait le chrono « 6:60.0 », ligne rejetée."""
    text = "period,elapsed,team,action,result\n1,1:00.03,A,shot,goal\n1,0:12.34,A,shot,goal\n1,2:59.99,B,shot,saved\n"
    _, parsed, errors, _ = merge_csv_files([("e.csv", text)])
    assert not errors, errors
    assert sorted(e['chrono'] for e in parsed) == [300.0, 420.0, 467.7]


def test_numeric_situation_spellings_and_double_exclusions_are_translated():
    """P2-70 : « 6x5 », « 6c4 », « 4v5 », « 5c5 » étaient rejetés comme situations inconnues."""
    text = ("periode,chrono,equipe,type,issue,situation\n"
            "1,7:00,A,tir,but,6x5\n1,6:00,A,tir,arret,6c4\n1,5:00,B,tir,but,4v5\n1,4:00,B,tir,but,5c5\n1,3:00,A,tir,but,7c3\n")
    _, parsed, errors, _ = merge_csv_files([("s.csv", text)])
    assert [e['situation'] for e in parsed] == ['superiorite', 'superiorite', 'inferiorite', 'jeu_place']
    assert len(errors) == 1 and 'ligne 6' in errors[0]


def test_spreadsheet_hms_clock_is_translated_and_bad_clock_message_is_readable():
    # P2-87 : « 00:07:30 » (h:mm:ss) = 7:30 ; « 6:15:00 » = « 6:15 » tapé m:ss et lu 6 h 15 par le tableur ;
    # « 1:02:03 » (vraie durée en heures) et « 7,5 » restent refusés, avec un message lisible (pas une erreur Python).
    text = ("periode,chrono,equipe,type,issue\n1,00:07:30,A,tir,but\n1,6:15:00,B,tir,but\n"
            "1,1:02:03,A,tir,but\n1,\"7,5\",B,tir,but\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert [e['chrono'] for e in parsed] == [450, 375]
    assert len(errors) == 2 and all('m:ss' in e for e in errors), errors
    assert not any('could not convert' in e for e in errors)


def test_ambiguous_time_header_error_says_how_to_rename():
    text = "period,time,team,action\n1,3:00,A,shot\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not parsed and 'temps_ecoule' in errors[0] and 'video_s' in errors[0]


def test_penalty_event_with_shot_result_is_a_penalty_shot():
    # P2-88 : « Penalty » + « Goal/Saved/Missed » = tir de penalty ; « Penalty » seul (concédé ? obtenu ?) reste refusé.
    text = ("Quarter,Clock,Team,Cap,Event,Result\n1,5:00,A,7,Penalty,Goal\n1,4:00,B,3,Penalty shot,Saved\n"
            "2,3:00,A,7,5m,Missed\n2,2:00,B,4,Penalty,\nTAB,,A,7,Penalty,Goal\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    shots = [(e['type'], e['issue'], e['situation']) for e in parsed]
    assert shots[:3] == [('tir', 'but', 'penalty'), ('tir', 'arret', 'penalty'), ('tir', 'hors_cadre', 'penalty')]
    assert shots[3][0] == 'tir' and shots[3][2] != 'penalty'  # séance de tirs au but : hors score du match
    assert len(errors) == 1 and 'ligne 5' in errors[0]


def test_french_club_sheet_vocabulary_is_translated_and_ambiguous_words_refused():
    # P2-89 : « Dehors », « À côté », « Sur le poteau », « Barre », « Exclusion 20s », « Nage d'engagement » traduits ;
    # « Raté » et « Cadré » (ambigus) restent refusés et listés.
    text = ("periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;Tir;Dehors\n1;6:50;A;5;Tir;À côté\n"
            "1;6:40;A;5;Tir;Sur le poteau\n1;6:30;A;5;Tir;Barre\n1;6:20;B;3;Exclusion 20s;\n"
            "1;8:00;A;2;Nage d'engagement;Gagné\n1;6:10;A;5;Tir;Raté\n1;6:00;A;5;Tir;Cadré\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert sorted((e['type'], e['issue']) for e in parsed) == sorted([
        ('tir', 'hors_cadre'), ('tir', 'hors_cadre'), ('tir', 'poteau'), ('tir', 'poteau'), ('exclusion', ''),
        ('sprint', 'gagne')])
    assert len(errors) == 2 and 'ligne 8' in errors[0] and 'ligne 9' in errors[1]
