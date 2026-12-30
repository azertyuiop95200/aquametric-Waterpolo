"""P2-2110 (lacune 650 (2), suite de P3-2100) : lien YouTube ouvert à un curseur COURT (&t=30s), vidéo du lien déjà à
Q1 1:30 : la page résultat dit qu'au moins 1:00 (6:00 si 8:00) du début de Q1 n'est dans aucune vidéo, mais la page
Statistiques ne bornait rien (``_video_diag`` renvoyait None dès ``capture_start``, P2-1920) : déroulé « … égalité 7:30
(sur 8:00 de périodes codées) ». La part sûrement hors du lien est désormais dite, et bornée quand la durée est connue
(chrono le plus haut que le début du lien peut montrer). Curseur long (P2-1920) : toujours rien."""
from analytics.cli import generate_report
from services.analysis_diagnostics import analysis_diagnostics, capture_start_outside_link


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


OBS = [_obs(30 + s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 80, 4)]
CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,1:00,A,4,tir,but,60\n"
       "1,0:30,B,9,tir,but,90\n")


def test_outside_part_from_diagnostic():
    d = analysis_diagnostics({"observations": OBS}, [], capture_start={"second": 30.0, "part": None})
    out = capture_start_outside_link(d["assumed_video_start"])
    assert out["hors_lien"] and out["assumed"] and out["sure"]
    assert out["missing_play_s"] == 360.0 and out["sure_missing_s"] == 60 and out["first_clock"] == 90
    d = analysis_diagnostics({"observations": OBS}, [], period_s=420, capture_start={"second": 30.0, "part": 2})
    out = capture_start_outside_link(d["video_start_in_period"])
    assert out["bound_clock"] == 120 and out["missing_play_s"] == 300.0 and out["part"] == 2 and not out.get("assumed")
    # curseur long : tout le début est dans le lien, rien n'est hors du lien
    long_obs = [_obs(465 + s, 1, 90 - s, 0, 0) for s in range(0, 80, 4)]
    d = analysis_diagnostics({"observations": long_obs}, [], capture_start={"second": 465.0, "part": None})
    assert capture_start_outside_link(d["assumed_video_start"]) is None


def test_stats_page_assumed_length_says_outside_without_bounding():
    d = analysis_diagnostics({"observations": OBS}, [], capture_start={"second": 30.0, "part": None})
    sup = {**capture_start_outside_link(d["assumed_video_start"]), "clock": 90}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video_suppose": sup})
    assert not errors
    assert ("début de P1 hors du lien (première lecture du tableau à P1 1:30, 0:30 de vidéo avant le curseur, durée de "
            "période non réglée : au moins 1:00 de jeu non filmées, 6:00 si les périodes durent 8:00)") in html
    assert "sur 8:00 de jeu :" in html and "périodes codées)" not in html.split("temps de jeu en tête")[1][:200]
    html, _ = generate_report(CSV + "2,5:00,A,4,tir,but,400\n", team_names=("Granville", "Lille"),
                              meta={"debut_video_suppose": sup})
    assert "P1 codée seulement à partir de 1:30 (début de période hors du lien)" in html


def test_stats_page_set_length_bounds_from_link_start():
    d = analysis_diagnostics({"observations": OBS}, [], period_s=420, capture_start={"second": 30.0, "part": None})
    dv = {**capture_start_outside_link(d["video_start_in_period"])}
    dv["clock"] = dv["bound_clock"]
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video": dv}, period_s=420)
    assert not errors
    assert ("début de P1 hors du lien jusqu'à P1 2:00 au plus tôt (première lecture du tableau à P1 1:30, 0:30 de vidéo "
            "avant le curseur : au moins 5:00 de jeu non filmées)") in html
    assert "Capture commencée au curseur du lien (0:30) :" in html
    # temps mesuré à partir de P1 2:00 : 2:00 de jeu (Granville 0:30 en tête, égalité 1:30)
    assert "Granville 0:30, Lille 0:00, égalité 1:30 (sur 2:00 de jeu filmé" in html
