"""P2-1524 : deux fichiers vidéo, le 2ᵉ commencé en cours de Q2 (Q2 5:56 juste après Q1 0:00), durée de période non
réglée (sonde du passage 569, vraie vidéo à bandeau). La page Statistiques disait « début de P2 (si les périodes durent
8:00) → P2 5:56 » (P2-1522) ; le rapport d'analyse vidéo n'en disait rien. Il le dit maintenant, sous la même hypothèse,
sans jamais l'affirmer ni le compter dans les morceaux absents prouvés."""
from services.analysis_diagnostics import analysis_diagnostics


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _two_files(q2_start=356, goal_in_gap=False):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89, 1, 0, 1, 0)]
    after = (1, 1) if goal_in_gap else (1, 0)
    q2 = [_obs(s, 2, q2_start - (s - 92), *(after if s < 131 else (after[0], after[1] + 1))) for s in range(92, 180, 4)]
    return q1 + q2


def test_debut_de_q2_dit_sous_hypothese():
    d = analysis_diagnostics({"observations": _two_files()}, [], team_names=("Granville", "Lille"))
    msg = d["message"]
    assert ("Début de Q2 peut-être absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 5:56 (saut de la "
            "vidéo) : 2:04 de jeu non filmées si les périodes durent 8:00 (durée de période non réglée, supposée") in msg
    assert "score lu inchangé (1–0) avant et après." in msg
    assert [g["kind"] for g in d["assumed_period_starts"]] == ["period_start"]
    assert not any(g.get("kind") == "period_start" for g in d["unfilmed_gaps"])  # jamais compté comme prouvé


def test_but_dans_le_morceau_dit():
    msg = analysis_diagnostics({"observations": _two_files(goal_in_gap=True)}, [])["message"]
    assert "score lu 1–0 avant, 1–1 après : but(s) dans ce morceau" in msg


def test_rien_quand_rien_ne_manque_ou_duree_reglee():
    assert "peut-être absent" not in analysis_diagnostics({"observations": _two_files(q2_start=475)}, [])["message"]
    # durée réglée : P2-1261 l'affirme (texte « période réglée à »), pas l'hypothèse
    d = analysis_diagnostics({"observations": _two_files()}, [], period_s=480)
    assert "peut-être absent" not in d["message"] and d["assumed_period_starts"] == []
    assert "période réglée à 8:00" in d["message"]
