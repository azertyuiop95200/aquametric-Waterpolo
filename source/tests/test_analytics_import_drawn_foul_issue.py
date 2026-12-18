"""P1-139 : faute dont l'issue dit « obtenue » = faute de l'AUTRE équipe (avant : comptée commise, inversée)."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import compute, load_events


def _merge(rows):
    text = "periode,chrono,equipe,joueur,type,issue,joueur2\n" + "\n".join(rows) + "\n"
    return merge_csv_files([("m.csv", text)])


def test_exclusion_with_drawn_issue_is_a_foul_of_the_other_team():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Drawn,", "2,3:00,B,4,Exclusion,Obtenue,",
                                   "3,1:00,A,9,Penalty conceded,Earned,", "4,5:00,A,2,Faute,Provoquée,"])
    assert not errors, errors
    got = sorted((e['periode'], e['equipe'], e['type'], e['joueur'], e['joueur2'], e['issue']) for e in parsed)
    assert got == [(1, 'B', 'exclusion', '', '7', ''), (2, 'A', 'exclusion', '', '4', ''),
                   (3, 'B', 'penalty_concede', '', '9', ''), (4, 'B', 'faute', '', '2', '')]
    S = compute(parsed)
    assert S['equipes']['A']['exclusions_obtenues'] == 1 and S['equipes']['A']['exclusions_commises'] == 1
    assert S['equipes']['A']['penalties_obtenus'] == 1 and S['equipes']['A']['penalties_concedes'] == 0
    assert S['joueuses'][('A', '7')]['excl_provoquees'] == 1


def test_committed_issue_is_cleared_and_kept_on_the_coded_team():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Committed,3"])
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['joueur2'], e['issue']) for e in parsed] == [('A', '7', '3', '')]


def test_drawn_issue_with_a_provoker_is_rejected_not_guessed():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Drawn,3"])
    assert parsed == [] and len(errors) == 1 and 'fautive' in errors[0]


def test_legacy_stored_drawn_issue_is_flagged():
    rows, _ = load_events("periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,exclusion,drawn\n")
    assert any("issue « obtenue »" in m for m in checks(rows))
    rows, _ = load_events("periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,exclusion,\n")
    assert not any("issue « obtenue »" in m for m in checks(rows))


def test_english_export_words_p2_99():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Penalty won,,", "1,5:10,B,3,Ball lost,,", "1,4:10,A,5,Shot clock violation,,",
                                   "1,8:00,A,1,Sprint won,,", "2,8:00,A,4,Swim off lost,,", "1,3:00,B,8,Shot on goal,Saved by GK,"])
    assert not errors, errors
    got = sorted((e['periode'], e['chrono'], e['equipe'], e['type'], e['issue'], e['joueur'], e['joueur2']) for e in parsed)
    assert got == [(1, 180, 'B', 'tir', 'arret', '8', ''), (1, 250, 'A', 'perte', 'fin_30s', '5', ''),
                   (1, 310, 'B', 'perte', '', '3', ''), (1, 370, 'B', 'penalty_concede', '', '', '7'),
                   (1, 480, 'A', 'sprint', '', '1', ''), (2, 480, 'B', 'sprint', '', '', '')]


def test_goal_with_situation_in_issue_column_p2_100():
    text = ("periode,chrono,equipe,joueur,type,issue,situation\n1,6:10,A,7,Goal,Penalty,\n1,5:10,B,3,Goal,Man up,\n"
            "1,4:10,A,5,Goal,6x5,superiorite\n1,3:10,A,5,Goal,6x5,contre-attaque\n")
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    got = sorted((e['chrono'], e['equipe'], e['type'], e['issue'], e['situation']) for e in parsed)
    assert got == [(250, 'A', 'tir', 'but', 'superiorite'), (310, 'B', 'tir', 'but', 'superiorite'),
                   (370, 'A', 'tir', 'but', 'penalty')]
    assert len(errors) == 1 and 'ligne 5' in errors[0]  # situations contradictoires : jamais tranché


def test_assist_rows_attach_to_the_goal_p2_101():
    text = ("periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"
            "1,6:10,A,7,Goal,,,\n1,6:10,A,3,Assist,,,\n"          # passeuse ajoutée au but
            "1,5:00,B,4,Shot,Goal,,\n1,5:00,B,4,Assist,,,\n"      # même joueuse : refus
            "2,4:00,A,9,Assist,,,\n"                              # pas de but : refus
            "2,3:00,A,5,Goal,,,2\n2,3:00,A,2,Assist,,,\n"         # déjà porté : ignoré
            "3,2:00,B,6,Goal,,penalty,\n3,2:00,B,1,Assist,,,\n")  # penalty : refus
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    goals = sorted((e['periode'], e['equipe'], e['joueur'], e['joueur2']) for e in parsed if e['type'] == 'tir')
    assert goals == [(1, 'A', '7', '3'), (1, 'B', '4', ''), (2, 'A', '5', '2'), (3, 'B', '6', '')]
    assert len(parsed) == 4 and len(errors) == 3, errors
    S = compute(parsed)
    assert S['joueuses'][('A', '3')]['passes_dec'] == 1 and S['equipes']['A']['passes_decisives'] == 2


def test_more_export_headers_p2_102():
    for text in ("Period,Remaining,Team,Player #,Event Type,Event Result,Assist\n1,6:10,A,7,Shot,Goal,3\n",
                 "Q,Clock,Team,No,Type,Outcome,Assisted by\n1,6:10,A,7,Shot,Goal,3\n",
                 "Quart-temps,Chrono,Équipe,N°,Action,Issue,Passeur\n1,6:10,A,7,Tir,But,3\n"):
        _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
        assert not errors, errors
        assert [(e['type'], e['issue'], e['joueur'], e['joueur2']) for e in parsed] == [('tir', 'but', '7', '3')]
    # Nom ET N° : le bonnet l'emporte (P1-54).
    _, parsed, _, _ = merge_csv_files([("m.csv", "Quart-temps,Chrono,Équipe,Joueuse,N°,Action,Issue\n1,6:10,A,Dupont,7,Tir,But\n")])
    assert parsed[0]['joueur'] == '7'


def test_unread_columns_are_reported_p2_103():
    conflicts = []
    text = "Period,Clock,Team,Cap,Player,Event,Result,Match ID,score,partie\n1,6:10,A,7,Dupont,Shot,Goal,12,1-0,\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)], conflicts=conflicts)
    assert not errors and len(parsed) == 1
    ignored = [c for c in conflicts if c.startswith('colonnes non lues')]
    # « Player » à côté du bonnet = nom de la joueuse (P2-230, avant : non lu) ; « score » et « partie » sont lus.
    assert ignored == ["colonnes non lues — m.csv : « Match ID »"]
    assert parsed[0]['joueur'] == '7' and parsed[0]['nom'] == 'Dupont'
    conflicts = []
    merge_csv_files([("m.csv", "periode,chrono,equipe,type,issue\n1,6:10,A,tir,but\n")], conflicts=conflicts)
    assert conflicts == []


def test_exclusion_with_duration_in_parentheses_p2_104():
    _, parsed, errors, _ = _merge(['1,6:10,A,7,Exclusion (20 sec),,', '1,5:10,B,3,Exclusion [20s],,'])
    assert not errors, errors
    assert sorted((e['equipe'], e['type']) for e in parsed) == [('A', 'exclusion'), ('B', 'exclusion')]


def test_assist_rows_attach_to_a_goal_in_another_file_p2_105():
    goals = "periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,Tir,But\n2,4:00,B,4,Tir,But\n3,2:00,A,5,Tir,But\n"
    assists = ("Period,Clock,Team,Cap,Event\n1,06:10,A,3,Assist\n"     # but dans l'autre fichier : rattachée
               "2,4:00,B,4,Assist\n"                                  # même joueuse que la buteuse : refus
               "4,1:00,A,9,Assist\n")                                 # aucun but nulle part : refus
    for files in ([("buts.csv", goals), ("passes.csv", assists)], [("passes.csv", assists), ("buts.csv", goals)]):
        _, parsed, errors, _ = merge_csv_files(files)
        got = sorted((e['periode'], e['equipe'], e['joueur'], e['joueur2']) for e in parsed)
        assert got == [(1, 'A', '7', '3'), (2, 'B', '4', ''), (3, 'A', '5', '')], got
        assert len(errors) == 2 and all(e.startswith('passes.csv') for e in errors), errors
        assert 'dans les fichiers importés' in errors[1]
        S = compute(parsed)
        assert S['joueuses'][('A', '3')]['passes_dec'] == 1 and S['equipes']['A']['passes_decisives'] == 1
    # Passeuse déjà portée par le but de l'autre fichier : ignorée, pas de double compte, pas d'erreur.
    _, parsed, errors, _ = merge_csv_files([("buts.csv", "periode,chrono,equipe,joueur,type,issue,joueur2\n1,6:10,A,7,Tir,But,3\n"),
                                            ("passes.csv", "periode,chrono,equipe,joueur,type\n1,6:10,A,3,Assist\n")])
    assert not errors and [(e['joueur'], e['joueur2']) for e in parsed] == [('7', '3')]


def test_club_column_is_the_team_only_without_another_team_column_p2_106():
    _, parsed, errors, _ = merge_csv_files([("m.csv", "Period,Clock,Club,Cap,Event,Result\n1,6:10,A,7,Shot,Goal\n")])
    assert not errors and [(e['equipe'], e['joueur']) for e in parsed] == [('A', '7')]
    # « Club » à côté de « Team » (dans n'importe quel ordre) : « Team » l'emporte, « Club » est listé comme non lu.
    for text in ("Period,Clock,Club,Team,Cap,Event,Result\n1,6:10,Granville,B,7,Shot,Goal\n",
                 "Period,Clock,Team,Club,Cap,Event,Result\n1,6:10,B,Granville,7,Shot,Goal\n"):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files([("m.csv", text)], conflicts=conflicts)
        assert not errors and [e['equipe'] for e in parsed] == ['B']
        assert conflicts == ["colonnes non lues — m.csv : « Club »"], conflicts


def test_goalkeeper_save_in_another_file_is_not_a_second_shot_p1_140():
    shots = "periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,Tir,Arrêt\n2,5:00,A,9,Tir,Arrêt\n2,5:00,A,4,Tir,Arrêt\n3,1:00,A,5,Tir,Arrêt\n"
    saves = ("periode,chrono,equipe,joueur,type,issue\n1,6:10,B,1,Arrêt,\n"   # un seul tir possible : fusionné
             "2,5:00,B,1,Arrêt,\n"                                          # deux tirs possibles : rien fusionné
             "4,2:00,B,13,Arrêt,\n")                                        # aucun tir : arrêt gardé (tir sans tireuse)
    for files in ([("tirs.csv", shots), ("gardiennes.csv", saves)], [("gardiennes.csv", saves), ("tirs.csv", shots)]):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
        assert not errors, errors
        got = sorted((e['periode'], e['joueur'], e['gardienne']) for e in parsed)
        assert got == [(1, '7', '1'), (2, '', '1'), (2, '4', ''), (2, '9', ''), (3, '5', ''), (4, '', '13')], got
        assert not any('P1 06:10' in c for c in conflicts), conflicts      # recouvrement résolu
        assert any('P2 05:00' in c for c in conflicts), conflicts          # non tranché : toujours à vérifier
        S = compute(parsed)
        assert S['equipes']['A']['tirs'] == 6 and S['equipes']['B']['arrets'] == 6
    # Tir déjà porteur de la même gardienne : la ligne de la gardienne est un doublon, pas un second tir.
    _, parsed, errors, _ = merge_csv_files([("tirs.csv", "periode,chrono,equipe,joueur,type,issue,gardienne\n1,6:10,A,7,Tir,Arrêt,1\n"),
                                            ("gardiennes.csv", "periode,chrono,equipe,joueur,type\n1,6:10,B,1,Save\n")])
    assert not errors and [(e['joueur'], e['gardienne']) for e in parsed] == [('7', '1')]


def test_drawn_and_committed_codings_of_the_same_foul_count_once_p1_141():
    same_file = ("periode,chrono,equipe,joueur,type,issue\n"
                 "1,6:10,A,7,Exclusion,Drawn\n1,6:10,B,4,Exclusion,\n"          # même exclusion vue des deux côtés
                 "2,3:00,A,9,Penalty drawn,\n2,3:00,B,2,Penalty conceded,\n"    # même penalty
                 "3,5:00,A,7,Exclusion,Drawn\n3,5:00,B,4,Exclusion,\n3,5:00,B,6,Exclusion,\n")  # double exclusion : non tranché
    _, parsed, errors, _ = merge_csv_files([("m.csv", same_file)])
    assert not errors, errors
    got = sorted((e['periode'], e['equipe'], e['type'], e['joueur'], e['joueur2']) for e in parsed)
    assert got == [(1, 'B', 'exclusion', '4', '7'), (2, 'B', 'penalty_concede', '2', '9'),
                   (3, 'B', 'exclusion', '', '7'), (3, 'B', 'exclusion', '4', ''), (3, 'B', 'exclusion', '6', '')], got
    # Même chose réparti sur deux fichiers (une feuille par équipe), dans les deux ordres ; recouvrement résolu.
    a = "periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,Exclusion,Drawn\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,6:10,B,4,Exclusion,\n"
    for files in ([("a.csv", a), ("b.csv", b)], [("b.csv", b), ("a.csv", a)]):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
        assert not errors and not conflicts, (errors, conflicts)
        assert [(e['equipe'], e['joueur'], e['joueur2']) for e in parsed] == [('B', '4', '7')]
        S = compute(parsed)
        assert S['equipes']['B']['exclusions_commises'] == 1 and S['equipes']['A']['exclusions_obtenues'] == 1
    # Fautive déjà codée avec une AUTRE provocatrice : rien n'est fusionné.
    _, parsed, _, _ = merge_csv_files([("m.csv", "periode,chrono,equipe,joueur,type,issue,joueur2\n"
                                                 "1,6:10,A,7,Exclusion,Drawn,\n1,6:10,B,4,Exclusion,,8\n")])
    assert len(parsed) == 2


def test_saved_coding_with_an_action_coded_on_both_sides_is_flagged_p1_142():
    text = ("periode,chrono,equipe,joueur,type,issue,joueur2,gardienne\n"
            "1,6:10,B,,exclusion,,7,\n1,6:10,B,4,exclusion,,,\n"
            "2,5:00,A,,tir,arret,,1\n2,5:00,A,9,tir,arret,,\n3,4:00,A,8,tir,but,,\n")
    events, errors = load_events(text)
    assert not errors
    msgs = [m for m in checks(events) if 'deux fois' in m]
    assert len(msgs) == 1 and msgs[0].startswith('2 actions peut-être codées'), msgs
    # Après fusion à l'import (P1-140 / P1-141) : plus rien à signaler.
    _, parsed, _, _ = merge_csv_files([("m.csv", "periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,Exclusion,Drawn\n"
                                                 "1,6:10,B,4,Exclusion,\n2,5:00,B,1,Save,\n2,5:00,A,9,Tir,Arrêt\n")])
    assert len(parsed) == 2 and not [m for m in checks(parsed) if 'deux fois' in m]


def test_sprint_coded_lost_and_won_counts_once_p1_143():
    a = "periode,chrono,equipe,joueur,type\n1,8:00,A,3,Sprint lost\n2,8:00,A,3,Sprint lost\n"
    b = "periode,chrono,equipe,joueur,type\n1,8:00,B,5,Sprint\n"
    for files in ([("a.csv", a), ("b.csv", b)], [("b.csv", b), ("a.csv", a)], [("m.csv", a + "1,8:00,B,5,Sprint\n")]):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
        assert not errors and not conflicts, (errors, conflicts)
        got = sorted((e['periode'], e['equipe'], e['joueur'], e['note']) for e in parsed)
        assert got == [(1, 'B', '5', 'sprint perdu par 3'), (2, 'B', '', 'sprint perdu par 3')], got
        assert compute(parsed)['equipes']['B']['sprints'] == 2


def test_goal_against_rows_are_goals_of_the_other_team_p2_107():
    # Une feuille par équipe : les buts encaissés de A (ligne de sa gardienne) = buts de B, fusionnés avec ceux codés par B.
    a = "periode,chrono,equipe,joueur,type\n1,6:10,A,1,Goal against\n2,3:00,A,1,But encaissé\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,6:10,B,9,Tir,But\n"
    for files in ([("a.csv", a), ("b.csv", b)], [("b.csv", b), ("a.csv", a)], [("m.csv", a + "1,6:10,B,9,Goal\n")]):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
        assert not errors and not conflicts, (errors, conflicts)
        got = sorted((e['periode'], e['equipe'], e['issue'], e['joueur'], e['gardienne']) for e in parsed)
        assert got == [(1, 'B', 'but', '9', '1'), (2, 'B', 'but', '', '1')], got
        S = compute(parsed)
        assert S['equipes']['B']['buts'] == 2 and S['equipes']['A']['buts'] == 0
    # Situation de supériorité sur la ligne de la gardienne : vue de qui ? Rejet expliqué.
    _, parsed, errors, _ = merge_csv_files([("m.csv", "periode,chrono,equipe,joueur,type,situation\n1,6:10,A,1,Goal against,6x5\n")])
    assert not parsed and len(errors) == 1 and 'but encaissé' in errors[0]


def test_anonymous_committed_foul_next_to_the_drawn_coding_is_flagged_not_merged():
    """Lacune du passage 57 : faute commise SANS fautive + même faute « obtenue » au même instant — jamais fusionnée
    (double exclusion possible) mais signalée par le contrôle de cohérence."""
    _, parsed, errors, _ = merge_csv_files([("m.csv", "periode,chrono,equipe,joueur,type,issue\n"
                                                      "1,6:10,A,7,Exclusion,Drawn\n1,6:10,B,,Exclusion,\n"
                                                      "2,5:00,B,1,Save,\n2,5:00,A,,Tir,Arrêt\n")])
    # L'arrêt anonyme est déjà fusionné à l'import (P1-140) ; la faute anonyme reste en deux lignes.
    assert not errors and len(parsed) == 3, (errors, parsed)
    msgs = [m for m in checks(parsed) if 'sans fautive ni provocatrice' in m or 'sans tireuse ni gardienne' in m]
    assert len(msgs) == 1 and msgs[0].startswith('1 action peut-être codée'), msgs
    # Codage enregistré (avant P1-140) avec un arrêt anonyme en double : signalé aussi.
    events, _ = load_events("periode,chrono,equipe,joueur,type,issue,gardienne\n2,5:00,A,,tir,arret,1\n2,5:00,A,,tir,arret,\n")
    assert [m for m in checks(events) if 'sans tireuse ni gardienne' in m]
    # Fautes anonymes seules, ou à des instants différents : rien à signaler.
    events, _ = load_events("periode,chrono,equipe,joueur,type,issue,joueur2\n1,6:10,B,,exclusion,,\n"
                            "1,6:00,B,,exclusion,,7\n2,1:00,B,,exclusion,,\n")
    assert not [m for m in checks(events) if 'ni provocatrice' in m]
