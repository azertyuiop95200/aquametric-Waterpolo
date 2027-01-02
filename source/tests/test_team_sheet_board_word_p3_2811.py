"""P3-2811 (lacune 720 (3)) : « le total du tableau d'équipes n'est pas vérifié par le tableau » → « … par le tableau de score »
(« le tableau » se lisait comme le tableau d'équipes qui vient d'être cité). Feuille par joueuse : inchangé."""
from match_stats_routes import _team_sheet_wording


def test_tableau_de_score_nomme():
    for tail in ("n'est pas vérifié par le tableau.", "n'est donc pas vérifié par le tableau."):
        out = _team_sheet_wording(f"… l'écart ne vient pas de P2, P3, P4 (non filmées), le total de la feuille {tail} Buts …")
        assert f"le total du tableau d'équipes {tail[:-1]} de score. Buts …" in out, out


def test_feuille_inchangee():
    msg = "… le total de la feuille n'est donc pas vérifié par le tableau."
    assert _team_sheet_wording(msg).endswith("vérifié par le tableau de score.")  # fichier nommé tableau d'équipes
    from analytics.app_bridge import score_check
    check = score_check({"A": 2, "B": 1}, {"left": 1, "right": 0, "second": 49.8}, source="feuille", a_side="left",
                        video_end={"period": 1, "clock": 40.0, "second": 49.8})
    assert "par le tableau de score" not in check["message"]  # feuille par joueuse (sans _team_sheet_wording) : inchangé
