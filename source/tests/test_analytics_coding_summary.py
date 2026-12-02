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
