"""P3-2586 (lacune 694 / 697) : match YouTube en plusieurs liens, buts déjà au score à la première image du lien 1 :
« marqués avant le début de la vidéo » → « avant le début de la vidéo 1 (premier lien du match) ». Vidéo seule : inchangé
(test P2-1460)."""
from services.analysis_diagnostics import goals_reconciliation


def _obs(second, left, right, part):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": 1,
            "clock_seconds": 300 - second, "partie": part}


LATEST = {"left": 2, "right": 1, "second": 118.0}


def test_goals_before_first_link():
    obs = [_obs(t, 2, 1, 1) for t in range(0, 60, 2)] + [_obs(t, 2, 1, 2) for t in range(60, 120, 2)]
    gr = goals_reconciliation(obs, [], LATEST)
    assert gr and gr["ranges"], gr
    for r in gr["ranges"]:
        assert "avant le début de la vidéo 1 (premier lien du match), non filmé" in r["label"], r["label"]
    single = [dict(o, partie=None) for o in obs]
    assert all("avant le début de la vidéo, non filmé" in r["label"]
               for r in goals_reconciliation(single, [], LATEST)["ranges"])
