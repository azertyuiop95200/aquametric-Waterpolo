"""P3-1760 (lacune du passage 615, `sonde_un_fichier_pause.py --q1-coupe 30 --feuilles ecart`) : feuilles de P1 2–0, de P2 1–1,
vidéo arrêtée en P2 (tableau 2–1), tableau lu 1–0 dès le début de P2. Page résultat / rapport : « à vérifier (but marqué à la fin
de P2 après la dernière lecture, …) » alors que le manque est d'avant P2 (le tableau compte déjà moins de buts que la feuille de
P1 au début de P2 ; dit par P2-1721 sur la page Statistiques seulement). Rien n'est corrigé ni affirmé."""
from analytics.app_bridge import score_check
from services.analysis_diagnostics import video_end_unfilmed

OCR = {"left": 2, "right": 1, "second": 120.0}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
START = {"left": 1, "right": 0, "clock": 480.0, "second": 31.0}


def _end(start=START, **kw):
    return dict({"period": 2, "clock": 390.0, "second": 120.0, "later_periods": [3, 4], "period_start": start}, **kw)


def _msg(end, a_side="left", q=Q):
    return score_check({"A": 3, "B": 1}, OCR, source="feuille", a_side=a_side, video_end=end, sheet_period_goals=q)["message"]


def test_tableau_deja_en_retard_au_debut_de_la_periode_de_l_arret():
    msg = _msg(_end())
    assert ("Buts des feuilles de P1 à P2 : 3–1, alors que le tableau affichait 2–1 à ce moment : à vérifier (feuille ou "
            "lecture du tableau ; le tableau lu en P2 8:00 (1–0, première lecture de P2) compte déjà moins de buts que la "
            "feuille de P1, un but marqué à la fin de P2 après la dernière lecture ne l'explique pas).") in msg, msg
    assert "but marqué à la fin de P2 après la dernière lecture, feuille" not in msg
    # côtés inconnus : 1–0 et 0–1 sont tous deux en retard sur 2–0 → même phrase
    assert "première lecture de P2" in _msg(_end(), a_side=None)
    # captures du lien en attente : la cause « pas encore vu » ne l'explique pas non plus
    msg = _msg(_end(uncaptured_parts=[3]))
    assert "première lecture de P2" in msg and "peut simplement ne pas encore avoir été vu" not in msg, msg


def test_tableau_au_debut_de_periode_conforme_inchange():
    # début de P2 lu 2–0 (comme la feuille de P1) : un but à la fin de P2 reste une cause possible → message inchangé
    msg = _msg(_end({"left": 2, "right": 0, "clock": 480.0, "second": 31.0}))
    assert msg.endswith("à vérifier (but marqué à la fin de P2 après la dernière lecture, feuille ou lecture du tableau)."), msg
    # sans lecture du début de période (anciens diagnostics) : inchangé
    msg = _msg({"period": 2, "clock": 390.0, "second": 120.0, "later_periods": [3, 4]})
    assert "première lecture de P2" not in msg, msg


def test_tableau_d_equipes_par_periode():
    q = dict(Q, doc="tableau")
    msg = _msg(_end(), q=q)
    assert ("le tableau de score lu en P2 8:00 (1–0, première lecture de P2) compte déjà moins de buts que le tableau "
            "d'équipes de P1") in msg, msg


def test_diagnostic_garde_la_premiere_lecture_confirmee_de_la_periode():
    obs = []
    for i, (p, c, h, a) in enumerate([(1, 90, 0, 0), (1, 80, 0, 0), (1, 70, 0, 0), (2, 480, 1, 0), (2, 470, 1, 0),
                                      (2, 460, 1, 0), (2, 440, 1, 1), (2, 430, 1, 1), (2, 420, 1, 1)]):
        obs.append({"second": float(i * 10), "period": p, "clock_seconds": c, "clock": f"{c // 60}:{c % 60:02d}",
                    "home_score": h, "away_score": a, "ocr_confidence": 0.95, "score_confidence": 0.95})
    end = video_end_unfilmed(obs)
    assert end and end["period"] == 2, end
    assert end.get("period_start", {}).get("left") == 1 and end["period_start"]["right"] == 0, end
    assert end["period_start"]["clock"] == 480, end
