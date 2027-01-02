"""P3-1720 (sonde du passage 612, `sonde_youtube_capture.py --vitesse 1 --sans-but-lille --tableaux ecart`) : tableau de totaux
par équipe importé SEUL, avec un score par période, et vidéo / captures du lien arrêtées avant la fin du match : le contrôle avec
le tableau de score disait seulement « le total du tableau d'équipes n'est donc pas vérifié », sans comparer le score de la période
de l'arrêt au dernier score lu (fait pour les feuilles par joueuse de période depuis P3-1617)."""
from analytics.app_bridge import score_check
from match_stats_routes import _team_period_goals_arg, _team_sheet_wording

OCR = {"left": 1, "right": 0, "second": 49.8}
END = {"period": 1, "clock": 40.0, "second": 49.8}


def _msg(goals, sheet):
    check = score_check(goals, OCR, source="feuille", a_side="left", video_end=END, sheet_period_goals=_team_period_goals_arg(sheet))
    return check["status"], _team_sheet_wording(check["message"])


def test_ecart_dans_la_periode_de_l_arret_nomme_tableau_d_equipes():
    sheet = {"A": {"buts": 2}, "B": {"buts": 1},
             "periodes": {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    status, msg = _msg({"A": 2, "B": 1}, sheet)
    assert status == "partiel"
    # P3-1780 : le tableau d'équipes ne compte aucun but en P2–P4 : l'écart n'est plus attribué aux périodes non filmées
    assert msg.endswith("; d'après le tableau d'équipes de P2, P3, P4, aucun but n'est marqué après P1 : l'écart ne vient pas de "
                        "P2, P3, P4 (non filmées), "
                        "le total du tableau d'équipes n'est pas vérifié par le tableau de score. Buts du tableau d'équipes de P1 : "
                        "2–1, alors que le tableau de score affichait 1–0 à ce moment : à vérifier (but marqué à la fin de P1 "
                        "après la dernière lecture, tableau d'équipes ou lecture du tableau de score)."), msg


def test_concordant_et_periodes_suivantes():
    sheet = {"A": {"buts": 2}, "B": {"buts": 0},
             "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    _status, msg = _msg({"A": 2, "B": 0}, sheet)
    assert msg.endswith("Buts du tableau d'équipes de P1 : 1–0, comme le tableau de score à ce moment ; le but du tableau "
                        "d'équipes de P2 n'a pas été filmé (aucun but du tableau d'équipes de P3, P4)."), msg
    # tableau qui compte déjà plus que le tableau d'équipes jusqu'à la fin de P1
    sheet["periodes"][1], sheet["periodes"][2] = {"A": 0, "B": 0}, {"A": 2, "B": 0}
    _status, msg = _msg({"A": 2, "B": 0}, sheet)
    assert ("Buts du tableau d'équipes de P1 : 0–0, alors que le tableau de score affichait déjà 1–0 à ce moment : à vérifier "
            "(tableau d'équipes ou lecture du tableau de score ; le tableau de score compte déjà plus de buts que le tableau "
            "d'équipes jusqu'à la fin de P1") in msg, msg


def test_sans_score_par_periode_complet_rien_ajoute():
    assert _team_period_goals_arg({"A": {"buts": 2}, "B": {"buts": 1}}) is None
    assert _team_period_goals_arg({"A": {}, "B": {}, "periodes": {1: {"A": 1}}}) is None  # valeur manquante ≠ zéro
    halves = _team_period_goals_arg({"A": {}, "B": {}, "mi_temps": {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}}})
    assert halves == {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}, "doc": "tableau", "halves": True}
    # feuille par joueuse : libellés inchangés (P3-1617)
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=END,
                      sheet_period_goals={1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}})["message"]
    assert ("Buts de la feuille de P1 : 1–0, comme le tableau à ce moment ; les 2 buts de la feuille de P2 n'ont pas été "
            "filmés (aucun but des feuilles de P3, P4).") in msg, msg
