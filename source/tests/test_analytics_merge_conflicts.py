from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue\n"


def test_partial_overlap_between_files_is_kept_but_flagged():
    a = HEAD + "1,07:00,A,4,tir,but\n1,05:00,B,2,tir,arret\n"
    b = HEAD + "1,7:00,A,9,tir,but\n1,05:00,B,2,tir,arret\n2,06:00,A,4,tir,hors_cadre\n"
    conflicts = []
    _, parsed, errors, dup = merge_csv_files([("a.csv", a), ("b.csv", b)], conflicts=conflicts)
    assert not errors and dup == 1                 # ligne strictement identique comptée une fois
    assert len(parsed) == 4                         # la ligne divergente n'est ni supprimée ni fusionnée
    assert len(conflicts) == 1 and "b.csv, ligne 2" in conflicts[0] and "a.csv" in conflicts[0]
    assert "P1 07:00" in conflicts[0] and "à vérifier" in conflicts[0]


def test_same_instant_inside_one_file_is_not_a_conflict():
    a = HEAD + "1,07:00,A,4,tir,but\n1,07:00,A,9,tir,arret\n"
    conflicts = []
    merge_csv_files([("a.csv", a)], conflicts=conflicts)
    assert conflicts == []


def test_conflicts_argument_is_optional():
    assert len(merge_csv_files([("a.csv", HEAD + "1,07:00,A,4,tir,but\n")])) == 4


def test_team_names_in_equipe_column_are_mapped_only_when_unambiguous():
    from analytics.app_bridge import team_aliases
    text = HEAD + "1,07:00,Lille UC,4,tir,but\n1,06:00,cn  marseille,7,tir,but\n1,05:00,Inconnue,3,tir,but\n"
    aliases = team_aliases("Lille-UC", "CN Marseille")
    _, parsed, errors, _ = merge_csv_files([("export.csv", text)], aliases=aliases)
    assert [e["equipe"] for e in parsed] == ["A", "B"]
    assert len(errors) == 1 and "ligne 4" in errors[0]  # nom inconnu : rejeté, jamais deviné
    assert team_aliases("Lille", "lille") == {} and team_aliases("", "X") == {}
    _, parsed, errors, _ = merge_csv_files([("export.csv", text)])
    assert parsed == [] and len(errors) == 3  # sans correspondance, comportement inchangé


def test_vocabulary_of_other_tools_is_translated_without_guessing():
    text = ("periode,chrono,equipe,joueur,type,issue,situation\n"
            "1,07:00,A,4,Tir,Arrêt,Supériorité\n1,06:30,A,4,shot,goal,6v5\n1,06:00,B,7,But,,contre-attaque\n"
            "1,05:00,A,2,Passe,Ratée,\n1,04:00,A,2,pass,raté,\n1,03:00,B,9,tir,lob,\n")
    _, parsed, errors, _ = merge_csv_files([("autre_outil.csv", text)])
    got = [(e["type"], e["issue"], e["situation"]) for e in parsed]
    assert got == [("tir", "arret", "superiorite"), ("tir", "but", "superiorite"), ("tir", "but", "contre_attaque"),
                   ("passe", "ratee", "jeu_place")]
    # « raté » est ambigu (tir ou passe) et « lob » inconnu : rejetés et listés, jamais devinés
    assert len(errors) == 2 and "ligne 6" in errors[0] and "ligne 7" in errors[1]


def test_video_time_accepts_clock_formats():
    text = ("periode,chrono,equipe,type,issue,video_s\n1,07:00,A,tir,but,1:35\n1,06:00,A,tir,but,1:01:35\n"
            "1,05:00,A,tir,but,\"95,5\"\n1,04:00,A,tir,but,1:75\n")
    _, parsed, errors, _ = merge_csv_files([("v.csv", text)])
    assert [e["video_s"] for e in parsed] == [95.0, 3695.0, 95.5]
    assert len(errors) == 1 and "ligne 5" in errors[0]  # 1:75 incohérent : rejeté


def test_part_column_shifts_video_time_by_part_offset():
    from analytics.app_bridge import merge_csv_files
    head = 'periode,chrono,equipe,joueur,type,issue,video_s,partie\n'
    p1 = head + '1,7:00,A,3,tir,but,60,1\n'
    p2 = head + '3,6:00,B,4,tir,arret,1:30,2\n3,5:00,B,4,tir,but,95,\n'
    text, parsed, errors, _ = merge_csv_files([('p1.csv', p1), ('p2.csv', p2)], part_offsets=[0.0, 1200.5])
    assert not errors, errors
    by_issue = {e['issue']: e['video_s'] for e in parsed}
    assert by_issue['arret'] == 1290.5  # 90 s dans la partie 2 + 1200,5 s
    assert by_issue['but'] in (60.0, 95.0)  # sans partie : video_s pris tel quel
    assert 'partie' not in text.split('\n', 1)[0]


def test_unknown_part_is_rejected_not_guessed():
    from analytics.app_bridge import merge_csv_files
    head = 'periode,chrono,equipe,type,issue,video_s,partie\n'
    csv = head + '1,7:00,A,tir,but,60,3\n1,6:00,A,tir,but,61,x\n1,5:00,A,tir,but,62,1\n'
    _, parsed, errors, _ = merge_csv_files([('f.csv', csv)], part_offsets=[0.0, 600.0])
    assert len(parsed) == 1 and parsed[0]['video_s'] == 62.0
    assert any('partie 3 inconnue' in e for e in errors) and any('illisible' in e for e in errors)
    # vidéo unique : seule la partie 1 est acceptée, sans décalage
    _, parsed, errors, _ = merge_csv_files([('f.csv', head + '1,7:00,A,tir,but,60,1\n1,6:00,A,tir,but,60,2\n')])
    assert len(parsed) == 1 and parsed[0]['video_s'] == 60.0 and 'aucune vidéo assemblée' in errors[0]
