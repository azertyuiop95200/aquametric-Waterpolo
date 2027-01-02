"""P3-2750 (sonde 715 : `sonde_deux_fichiers.py --trois --dater --lille-goal-unfilmed --feuilles mt-ecart --tableaux ecart
--xlsx classeur-equipes --duree 7:00`) : le candidat « variation du score » vu de part et d'autre d'une fin de période
dont la fin manque disait « fin de Q2 absente de la vidéo (périodes de 7:00) » sans la quantité, alors que le début
manquant d'une période la donne (« environ 59 s de jeu ») et que le diagnostic dit « au moins 270 s de jeu absentes »."""
from services.autonomous_engine import infer_candidates


def _row(second, period, clock, home, away):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False, "roi_name": "top"}


def _cands(q3_first):
    rows = [_row(s, 2, 300 - s, 1, 0) for s in (0, 10, 20, 30)]  # Q2 lue jusqu'à 4:30
    rows += [_row(33.2 + 10 * k, 3, q3_first - 10 * k, 2, 0) for k in range(4)]
    return [c for c in infer_candidates(rows, [], period_s=420)
            if c.evidence.get("time_precision") == "score_bracket_across_period_end"]


def test_end_only_amount():
    [c] = _cands(417)
    assert "fin de Q2 absente de la vidéo (périodes de 7:00), soit au moins 270 s de jeu ; le but" in c.summary, c.summary


def test_both_ends_amount():
    [c] = _cands(380)
    # 4:30 de fin de Q2 + 0:40 de début de Q3 − 3,2 s de vidéo
    assert "fin de Q2 et début de Q3 absents de la vidéo (périodes de 7:00), soit au moins 307 s de jeu" in c.summary, c.summary
