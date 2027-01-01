"""P2-2520 (sonde 692 : lien YouTube en 2 parties capturées l'une après l'autre) : les instants du rapport agrégé sont
ceux de la CHRONOLOGIE du match (partie 2 décalée de la durée de la partie 1), mais le diagnostic, le sommaire du ZIP et
la page Statistiques disaient « à 179,9 s de la vidéo » (il n'y a pas une vidéo de 179,9 s) et « saut de la vidéo »
pour le passage d'un lien au suivant. Désormais : « 179,9 s de la chronologie du match (89,9 s de la vidéo 2) »,
« passage de la vidéo 1 à la vidéo 2 », et « non filmées (dans aucun lien du match) »."""
from services.analysis_diagnostics import analysis_diagnostics, place_fr


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _two_links():
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.9, 1, 0, 1, 0)]
    q2 = [_obs(s, 2, 90 - (s - 90), 1, 0 if s < 131 else 1) for s in range(90, 180, 4)] + [_obs(179.9, 2, 0, 1, 1)]
    return q1 + q2


def _auto(parts=True):
    auto = {"observations": _two_links()}
    if parts:
        auto["summary"] = {"capture_parts": [{"part": 1, "offset_s": 0.0, "summary": {}},
                                             {"part": 2, "offset_s": 90.0, "summary": {}}]}
    return auto


def test_chronologie_des_liens_dite():
    d = analysis_diagnostics(_auto(), [], team_names=("Granville", "Lille"))
    msg = d["message"]
    assert ("Vidéo arrêtée avant la fin du match (dernière lecture du tableau : Q2 0:00, à 179,9 s de la chronologie "
            "du match, soit 89,9 s de la vidéo 2, la dernière du match) : Q3, Q4 non filmées (dans aucun lien du "
            "match)") in msg
    assert "puis Q2 lue dès 1:30 (passage de la vidéo 1 à la vidéo 2)" in msg
    assert "de la vidéo) : Q3" not in msg and "saut de la vidéo" not in msg
    assert d["latest_score_place"] == "179,9 s de la chronologie du match (89,9 s de la vidéo 2)"


def test_video_unique_inchangee():
    d = analysis_diagnostics(_auto(parts=False), [], team_names=("Granville", "Lille"))
    msg = d["message"]
    assert "Vidéo arrêtée avant la fin du match (dernière lecture du tableau : Q2 0:00, à 179,9 s de la vidéo)" in msg
    assert "(saut de la vidéo)" in msg
    assert d["latest_score_place"] is None


def test_place_fr():
    assert place_fr(12.0) == "12,0 s de la vidéo"
    parts = [(1, 0.0), (2, 90.0)]
    assert place_fr(32.1, parts) == "32,1 s de la chronologie du match (32,1 s de la vidéo 1)"
    assert place_fr(131.7, parts) == "131,7 s de la chronologie du match (41,7 s de la vidéo 2)"


def test_readme_zip_dit_la_chronologie():
    from services.analysis_product import _video_analysis_readme
    d = analysis_diagnostics(_auto(), [], team_names=("Granville", "Lille"))
    text = _video_analysis_readme({"diagnostics": d, "automatic": _auto()}, True)
    assert ("Dernier score relu au tableau : 1–1 à 179,9 s de la chronologie du match (89,9 s de la vidéo 2)") in text
    plain = _video_analysis_readme({"diagnostics": analysis_diagnostics(_auto(False), []), "automatic": _auto(False)}, True)
    assert "1–1 à 179,9 s de la vidéo" in plain


def test_derniere_lecture_hors_de_la_derniere_video():
    """Lien 2 = même vidéo que le lien 1 (passage revu) : la dernière lecture retenue est dans la vidéo 1, qui n'est pas
    « la dernière du match »."""
    auto = {"observations": [o for o in _two_links() if o["second"] < 90],
            "summary": {"capture_parts": [{"part": 1, "offset_s": 0.0}, {"part": 2, "offset_s": 90.0}]}}
    msg = analysis_diagnostics(auto, [])["message"]
    assert ("Vidéo arrêtée avant la fin du match (dernière lecture du tableau : Q1 0:00, à 89,9 s de la chronologie du "
            "match, soit 89,9 s de la vidéo 1) : Q2, Q3, Q4 non filmées ; aucune action") in msg
    assert "la dernière du match" not in msg and "dans aucun lien du match" not in msg
