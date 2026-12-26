"""P2-1484 : vidéo arrêtée avant la fin du match + codage du match entier : le contrôle tableau / codage compare le dernier
score relu au score CODÉ À CE MOMENT (dernier chrono lu), au lieu de dire seulement « en dessous du score codé »."""
from analytics.app_bridge import coded_score_at_video_end, score_check
from analytics.events import load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CODING = HEAD + ("1,7:00,A,5,tir,but,\n1,5:30,B,3,tir,arret,\n1,3:50,A,9,tir,but,\n2,6:40,B,3,tir,but,\n"
                 "3,7:10,A,11,tir,but,\n4,5:00,B,3,tir,but,\n4,0:20,A,5,tir,but,\n")


def _rows(text=CODING):
    rows, errors = load_events(text)
    assert not errors
    return rows


def test_score_at_video_end_matches_board():
    rows = _rows()
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 450, "second": 29.75})
    assert end == {"A": 0, "B": 0, "after": 6, "period": 1, "clock": 450.0, "second": 29.75}
    check = score_check({"A": 4, "B": 2}, {"left": 0, "right": 0, "second": 29.75}, end_score=end)
    assert check["status"] == "partiel" and check["end_score_match"] is True
    assert ("À la fin de la vidéo (dernier chrono lu au tableau : Q1 7:30, à 29,8 s), le codage donnait 0–0, comme le "
            "tableau : les 6 buts codés après ce moment n'ont pas été filmés") in check["message"]
    # Vidéo arrêtée en Q2 à 5:00 : 2–1 codé à ce moment.
    end = coded_score_at_video_end(rows, {"period": 2, "clock": 300, "second": 600})
    assert (end["A"], end["B"], end["after"]) == (2, 1, 3)
    check = score_check({"A": 4, "B": 2}, {"left": 1, "right": 2, "second": 600}, end_score=end, a_side="right")
    assert check["end_score_match"] is True and "le codage donnait 2–1, comme le tableau" in check["message"]
    # Côtés prouvés et inversés : pas « comme le tableau ».
    check = score_check({"A": 4, "B": 2}, {"left": 2, "right": 1, "second": 600}, end_score=end, a_side="right")
    assert "comme le tableau" not in check["message"]


def test_score_at_video_end_differs_or_undecidable():
    rows = _rows()
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 200, "second": 300})  # après le 2e but codé (3:50)
    assert (end["A"], end["B"], end["after"]) == (2, 0, 4)
    check = score_check({"A": 4, "B": 2}, {"left": 1, "right": 0, "second": 300}, end_score=end)
    assert check["status"] == "partiel" and check["end_score_match"] is False
    assert "le codage donnait 2–0, alors que le tableau affichait 1–0 : à vérifier" in check["message"]
    # But codé à la seconde près de la fin de la vidéo : indécidable, rien d'ajouté.
    assert coded_score_at_video_end(rows, {"period": 1, "clock": 421, "second": 40}) is None
    # Aucun but codé après la fin de la vidéo : contrôle habituel.
    assert coded_score_at_video_end(rows, {"period": 4, "clock": 10, "second": 2000}) is None
    # But codé sans chrono exploitable : rien.
    assert coded_score_at_video_end([dict(r, t=None) if r["periode"] == 3 else r for r in rows],
                                    {"period": 1, "clock": 450, "second": 30}) is None
    # Sans end_score, ou feuille de totaux : message inchangé.
    plain = score_check({"A": 4, "B": 2}, {"left": 0, "right": 0, "second": 30})
    assert plain["message"].endswith("la lecture du tableau peut s'arrêter avant la fin du match.")
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 450, "second": 30})
    assert score_check({"A": 4, "B": 2}, {"left": 0, "right": 0, "second": 30}, source="feuille",
                       end_score=end)["message"].endswith("avant la fin du match.")
    # Concordant (score final relu) : jamais modifié.
    assert "fin de la vidéo" not in score_check({"A": 4, "B": 2}, {"left": 4, "right": 2}, end_score=end)["message"]
