"""P2-1920 (sonde 632) : lien YouTube ouvert au curseur (&t=465s) et capturé à partir de là, première lecture du tableau
Q1 1:30 à 465 s : rien ne disait que le début de Q1 manque — P2-1469 / P2-1880 comptaient les 7:45 d'avant la capture
comme du jeu filmé (8:00 − 1:30 − 465 s < 0). Maintenant : « Capture du lien commencée à 7:45 (curseur du lien), en cours
de Q1 : … début de Q1 pas encore capturé … recapturer le lien depuis 0:00 » (jamais « non filmé » ; rien n'est compté) ;
la page Statistiques ne borne rien (le début est codable sur le lecteur du lien).
P3-2585 : lien unique → « 465,0 s de la vidéo » (« de la chronologie du match » seulement pour une partie d'un match en
plusieurs liens), comme « Vidéo arrêtée … à … s de la vidéo » dans le même message."""
from types import SimpleNamespace

import match_stats_routes as msr
from services import analysis_product
from services.analysis_diagnostics import analysis_diagnostics, video_start_in_period


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _capture(start=465, clock0=90, n=20):
    return [_obs(start + s, 1, clock0 - s, 1 if s >= 32 else 0, 0) for s in range(0, n * 4, 4)]


def test_single_link_capture_from_cursor():
    obs = _capture()
    # sans le curseur : les 7:45 d'avant la première lecture passaient pour du jeu filmé → rien
    assert analysis_diagnostics({"observations": obs}, [])["assumed_video_start"] is None
    d = analysis_diagnostics({"observations": obs}, [], capture_start={"second": 465.0, "part": None})
    assert (" Capture du lien commencée à 7:45 (curseur du lien), en cours de Q1 : première lecture du tableau Q1 1:30 à "
            "465,0 s de la vidéo — début de Q1 pas encore capturé (6:30 de jeu si les périodes durent 8:00 "
            "(durée de période non réglée, supposée ; la régler dans « Coder le match » pour l’affirmer)) : de 0:00 à 7:45 "
            "du lien, rien n’est mesuré ; recapturer le lien depuis 0:00 pour le mesurer ; aucune action de ces moments "
            "n’est vue.") in d["message"]
    assert "Début de Q1 peut-être absent" not in d["message"]
    assert d["assumed_video_start"]["capture_start"] == {"second": 465.0, "part": None}


def test_part_one_and_set_period_length():
    d = analysis_diagnostics({"observations": _capture()}, [], period_s=480, capture_start={"second": 465.0, "part": 1})
    assert "Capture de la partie 1 du lien commencée à 7:45 (curseur du lien), en cours de Q1" in d["message"]
    assert "(6:30 de jeu, période réglée à 8:00) : de 0:00 à 7:45 de la partie 1 du lien" in d["message"]
    assert "Q1 1:30 à 465,0 s de la chronologie du match — début de Q1" in d["message"]  # P3-2585 : partie : inchangé
    assert "non filmé" not in d["message"].split("Vidéo arrêtée")[0]
    assert d["video_start_in_period"]["capture_start"]["part"] == 1
    # capture au curseur, mais début de période lu (Q1 7:58) : rien
    assert video_start_in_period(_capture(clock0=478), 480, 465.0) is None


def test_stats_page_does_not_bound(monkeypatch):
    diag = {"video_start_in_period": {"period": 1, "clock": 90, "capture_start": {"second": 465.0, "part": 1}},
            "assumed_video_start": {"period": 1, "clock": 90, "assumed": True, "capture_start": {"second": 465.0}}}
    monkeypatch.setattr(analysis_product, "cached_snapshot", lambda db, match: {"diagnostics": diag})
    assert msr._video_diag(None, SimpleNamespace(id=1), "video_start_in_period") is None
    assert msr._video_diag(None, SimpleNamespace(id=1), "assumed_video_start") is None
    diag["assumed_video_start"].pop("capture_start")
    assert msr._video_diag(None, SimpleNamespace(id=1), "assumed_video_start")["clock"] == 90


def test_link_capture_start():
    auto = SimpleNamespace(summary_json='{"source_time_offset_seconds": 465}')
    assert analysis_product._link_capture_start(auto) == {"second": 465.0, "part": None}
    assert analysis_product._link_capture_start(SimpleNamespace(summary_json='{"source_time_offset_seconds": 0}')) is None
    assert analysis_product._link_capture_start(None) is None
