from analytics.app_bridge import coding_summary

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note
1,07:30,A,4,tir,but,jeu_place,5,10,,,
1,06:00,B,7,tir,arret,superiorite,,,,,
2,05:00,A,9,tir,hors_cadre,jeu_place,,,,,
2,04:00,B,3,tir,but,jeu_place,,,,,
2,03:00,B,3,tir,but,contre_attaque,,,,,
2,02:00,A,5,exclusion,,,,,,,
"""


def test_summary_counts_only_coded_goals_and_reports_coverage():
    s = coding_summary(CSV)
    assert s["events"] == 6
    assert s["score"] == {"A": 1, "B": 2} and s["shots"] == {"A": 2, "B": 3}
    assert s["periods"] == [1, 2]
    assert len(s["coverage"]) == 12
    status = {r["famille"]: r["statut"] for r in s["coverage"]}
    assert status["Distances, vitesses, charge"] == "Non mesuré"        # pas de suivi vidéo
    assert status["Passes, réussite, réseau"] == "Non mesuré"           # aucune passe codée
    assert status["Fautes, exclusions, penalties"] == "Mesuré"
    assert s["measured"] + s["partial"] <= 12


def test_summary_is_none_without_valid_coding():
    assert coding_summary("") is None
    assert coding_summary("periode,chrono,equipe,type\n") is None


def test_score_check_compares_unordered_pair_and_never_corrects():
    from analytics.app_bridge import score_check
    assert score_check({"A": 3, "B": 5}, {"left": 5, "right": 3, "second": 1900})["status"] == "concordant"
    assert score_check({"A": 3, "B": 5}, {"left": 2, "right": 3, "second": 900})["status"] == "partiel"
    gap = score_check({"A": 3, "B": 5}, {"left": 6, "right": 3, "second": 1900})
    assert gap["status"] == "ecart" and "à vérifier" in gap["message"]
    assert score_check(None, {"left": 1, "right": 0}) is None
    assert score_check({"A": 1, "B": 0}, None) is None
    same_total = score_check({"A": 2, "B": 3}, {"left": 1, "right": 4})
    assert same_total["status"] == "ecart"


def test_summary_timeline_is_chronological_with_video_instants():
    csv_text = ("periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n"
                "2,05:00,B,3,tir,but,superiorite,,,,1500.5,\n1,07:30,A,4,tir,but,jeu_place,,,,95,\n")
    t = coding_summary(csv_text)["timeline"]
    assert [(r["periode"], r["chrono"]) for r in t] == [(1, "07:30"), (2, "05:00")]
    assert t[0]["video_s"] == 95.0 and t[0]["situation"] == "" and t[1]["situation"] == "superiorite"


def test_verified_events_use_detected_period_windows():
    from types import SimpleNamespace as N
    from analytics.app_bridge import app_events_to_rows, usable_period_bounds
    ctx = N(perspective='for', phase_tag='auto')
    ev = lambda s: N(event_type='goal', second=s, player=None, context_meta=ctx, note='')
    bounds = usable_period_bounds([{'start': 0, 'end': 900}, {'start': 1000, 'end': 1900},
                                   {'start': 2000, 'end': 2900}, {'start': 3000, 'end': 3900}])
    assert bounds[3] == (3000.0, 3900.0)
    rows = app_events_to_rows([ev(450), ev(1500), ev(3850), ev(1950)], period_bounds=bounds)
    assert [r['periode'] for r in rows] == [1, 2, 4, 2]
    assert rows[0]['chrono'] == '4:00' and rows[3]['chrono'] == '0:00'
    # 8-min slicing would have put the last event of a 65-min video in P4 0:00 regardless
    assert usable_period_bounds([{'start': 0, 'end': None}]) == []
    assert usable_period_bounds([{'start': 0, 'end': 900}, {'start': 800, 'end': 1700}]) == []
    assert usable_period_bounds([{'start': 0, 'end': 900}]) == []


def test_summary_uses_match_period_length_and_keeps_late_clock_rows():
    from analytics.app_bridge import coding_summary
    csv_text = 'periode,chrono,equipe,joueur,type,issue,situation\n1,9:30,A,5,tir,but,\n1,2:00,B,4,tir,but,\n'
    # Périodes de 10 min : le but à 9:30 restant compte dans le score (avant : écarté, score 0–1).
    assert coding_summary(csv_text, period_s=600)['score'] == {'A': 1, 'B': 1}
    assert coding_summary(csv_text)['score'] == {'A': 0, 'B': 1}  # défaut 8 min inchangé


def test_missing_regular_periods_are_reported_not_filled():
    """P1-58 : codage arrêté à la mi-temps / fichier d'une période → périodes manquantes signalées."""
    from analytics.app_bridge import coding_summary
    head = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    half = coding_summary(head + '1,7:00,A,5,tir,but,\n2,6:00,B,4,tir,arret,\n')
    assert half['missing_periods'] == [3, 4]
    full = coding_summary(head + ''.join(f'{p},5:00,A,5,tir,but,\n' for p in (1, 2, 3, 4)))
    assert full['missing_periods'] == []
    # La séance de tirs au but ne compte pas comme une période codée.
    only_so = coding_summary(head + '1,7:00,A,5,tir,but,\n5,0:00,A,3,tir,but,tirs_au_but\n')
    assert only_so['missing_periods'] == [2, 3, 4]


def test_stats_report_quality_lists_uncoded_periods():
    from analytics import events as ev, report
    rows, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,arret\n')
    S = ev.compute(rows)
    assert S['qualite']['periodes_non_codees'] == [3, 4]
    assert ev.compute(ev.load_events('periode,chrono,equipe,joueur,type,issue\n'
                                     + ''.join(f'{p},5:00,A,5,tir,but\n' for p in (1, 2, 3, 4)))[0])['qualite']['periodes_non_codees'] == []
    from analytics.cli import generate_report
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,arret\n')
    assert 'id="periodesNonCodees"' in html and 'P3, P4 — score et statistiques partiels' in html  # P3-1269 : « P3, P4 », plus « 3, 4 » (lu comme un nombre)
    assert 'id="scorePartiel"' in html  # bandeau sous le score de l'en-tête


def test_score_check_explains_gap_by_uncoded_periods():
    """P1-60 : tableau au-dessus du score codé + périodes non codées : écart à vérifier, cause probable nommée."""
    from analytics.app_bridge import score_check
    res = score_check({"A": 3, "B": 2}, {"left": 6, "right": 7, "second": 3000}, None, [3, 4])
    assert res["status"] == "ecart" and "périodes 3, 4 sans événement codé" in res["message"]
    assert "codage incomplet" not in score_check({"A": 3, "B": 2}, {"left": 6, "right": 7}, None, [])["message"]
    incompatible = score_check({"A": 3, "B": 2}, {"left": 1, "right": 7}, None, [4])
    assert incompatible["status"] == "ecart" and "codage incomplet" not in incompatible["message"]
