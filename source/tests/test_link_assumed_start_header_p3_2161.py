"""P3-2161 (lacune du passage 654) : lien YouTube capturé depuis un curseur court (&t=30s), vidéo déjà à P1 1:30, durée
de période non réglée : le déroulé disait « début de P1 hors du lien (…) », mais l'en-tête de la page Statistiques n'en
disait rien (le bandeau ``debutVideoSuppose`` de P2-2143 excluait ce cas), alors que le temps en tête compte ce début."""
from analytics.cli import generate_report
from services.analysis_diagnostics import analysis_diagnostics, capture_start_outside_link


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


OBS = [_obs(30 + s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 80, 4)]
CSV = "periode,chrono,equipe,joueur,type,issue,video_s\n1,1:00,A,4,tir,but,60\n1,0:30,B,9,tir,but,90\n"


def _sup(part=None):
    d = analysis_diagnostics({"observations": OBS}, [], capture_start={"second": 30.0, "part": part})
    return {**capture_start_outside_link(d["assumed_video_start"]), "clock": 90}


def test_header_says_start_outside_link():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video_suppose": _sup()})
    assert not errors
    banner = html.split('id="debutVideoSuppose"')[1].split("</p>")[0]
    assert ("Capture commencée au curseur du lien (0:30) : début de P1 hors du lien (première lecture du tableau à P1 1:30, "
            "0:30 de vidéo avant le curseur, durée de période non réglée : au moins 1:00 de jeu non filmées, 6:00 si les "
            "périodes durent 8:00) ; aucune action de ces moments n'est codée, mais le temps en tête et les périodes sans "
            "marquer les comptent depuis le début de P1") in banner.replace("&#x27;", "'")
    assert "Vidéo commencée à" not in banner


def test_part_of_link_named():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video_suppose": _sup(part=2)})
    assert "Capture commencée au curseur de la partie 2 du lien (0:30)" in html
