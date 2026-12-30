"""P3-1750 (sonde du passage 615, `sonde_youtube_capture.py --parties 2 --recapture courte-apres --recapture-partie 2 --vitesse 1
--feuilles juste --avant-capture`) : partie 2 du lien recapturée seulement sur 0:28, feuilles de P1 à P2 : 1–1, tableau lu 1–0
à l'arrêt des captures. Le contrôle disait « à vérifier (but marqué à la fin de P2 après la dernière lecture, feuille ou lecture
du tableau) » sans dire que la fin de P2 n'est simplement pas encore capturée. Rien n'est corrigé ni affirmé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 0, "second": 117.8}
Q = {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
SHORT = {"period": 2, "clock": 62.0, "second": 117.8,
         "capture_short": {"txt": "partie 2 du lien capturée seulement sur 0:28 (durée de la partie : 1:30)"}}


def _msg(end):
    return score_check({"A": 1, "B": 1}, OCR, source="feuille", a_side="left", video_end=end, sheet_period_goals=Q)["message"]


def test_capture_courte_de_la_derniere_partie():
    msg = _msg(SHORT)
    assert ("Buts des feuilles de P1 à P2 : 1–1, alors que le tableau affichait 1–0 à ce moment : à vérifier (but marqué à la "
            "fin de P2 après la dernière lecture, feuille ou lecture du tableau). Les captures du lien s'arrêtent avant la fin "
            "de P2 (partie 2 du lien capturée seulement sur 0:28 (durée de la partie : 1:30)) : un but marqué après la dernière "
            "lecture peut simplement ne pas encore avoir été vu.") in msg, msg


def test_partie_suivante_pas_encore_capturee():
    end = {"period": 2, "clock": 62.0, "second": 117.8, "uncaptured_parts": [3]}
    msg = _msg(end)
    assert ("Les captures du lien s'arrêtent avant la fin de P2 (partie 3 du lien pas encore capturée) : un but marqué après "
            "la dernière lecture peut simplement ne pas encore avoir été vu.") in msg, msg


def test_video_vraiment_arretee_inchangee():
    msg = _msg({"period": 2, "clock": 62.0, "second": 117.8})
    assert msg.endswith("à vérifier (but marqué à la fin de P2 après la dernière lecture, feuille ou lecture du tableau)."), msg
    assert "Les captures du lien" not in msg


def test_p3_1751_but_manquant_sur_une_feuille_anterieure():
    """P3-1751 (même sonde avec `--sans-but-lille --xml --tableaux ecart`) : feuille de P1 2–0, de P2 0–1, tableau lu 1–0 en P2 :
    le but de Granville qui manque au tableau est sur la feuille de P1 ; « but marqué à la fin de P2 » ne l'explique pas."""
    q = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
    for end in (SHORT, {"period": 2, "clock": 62.0, "second": 117.8}):
        msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=end, sheet_period_goals=q)["message"]
        # P3-2070 : des 2 buts qui manquent, seul celui de Granville (feuille de P1) n'est pas expliqué par la fin de P2
        assert ("Buts des feuilles de P1 à P2 : 2–1, alors que le tableau affichait 1–0 à ce moment : à vérifier (feuille ou "
                "lecture du tableau ; sur les 2 buts qui manquent au tableau, 1 n'est pas sur la feuille de P2 (un but marqué "
                "à la fin de P2 après la dernière lecture ne l'explique pas) ; l'autre, sur la feuille de P2, peut avoir été "
                "marqué après la dernière lecture).") in msg, msg
        assert "peut simplement ne pas encore avoir été vu" not in msg
    # côtés inconnus : aucun ordre n'explique l'écart par la feuille de P2 → même phrase ; un ordre qui l'explique → inchangé
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side=None, video_end=SHORT, sheet_period_goals=q)["message"]
    assert "ne sont pas sur la feuille de P2" in msg, msg
    msg = score_check({"A": 1, "B": 1}, OCR, source="feuille", a_side=None, video_end=SHORT, sheet_period_goals=Q)["message"]
    assert "ne sont pas sur la feuille de P2" not in msg and "peut simplement ne pas encore avoir été vu" in msg, msg
