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
