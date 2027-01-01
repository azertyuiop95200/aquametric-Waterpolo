"""P3-2601 (lacune 698) : match YouTube capturé en plusieurs liens (lectures de l'agrégat étiquetées ``partie``) : bandeaux
du rapport statistique « Vidéo commencée à P1 1:40 … mesurés à partir du début de la vidéo » et « Vidéo arrêtée … jusqu'à
la fin de la vidéo » — il y a plusieurs vidéos : c'est celle du premier lien qui commence, celle du dernier qui s'arrête.
Vidéo importée / lien unique : inchangé."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,1:20,A,4,tir,but,20\n1,0:40,B,7,tir,but,60\n2,6:00,A,9,tir,but,150\n")


def _obs(parts):
    out = [{"second": float(s), "period": 1, "clock_seconds": 100 - s, "home_score": 0 if s < 20 else 1,
            "away_score": 0 if s < 60 else 1, "ocr_confidence": .9} for s in range(0, 100, 4)]
    out += [{"second": 100.0 + s, "period": 2, "clock_seconds": 400 - s, "home_score": 1 if s < 50 else 2,
             "away_score": 1, "ocr_confidence": .9} for s in range(0, 100, 4)]
    return [dict(o, partie=1 if o["second"] < 100 else 2) for o in out] if parts else out


def _meta(parts):
    return {"debut_video": {"period": 1, "clock": 100, "second": 0.0},
            "fin_video": {"period": 2, "clock": 304.0, "second": 196.0, "later_periods": [3, 4]},
            "observations_tableau": _obs(parts)}


def _p(html, key):
    return html.split(f'id="{key}"')[1].split("</p>")[0]


def test_premier_et_dernier_lien_nommes():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=_meta(True))
    assert not errors
    start, end = _p(html, "debutVideo"), _p(html, "finVideo")
    assert "Vidéo 1 (premier lien du match) commencée à P1 1:40" in start, start
    assert "mesurés à partir du début de la vidéo 1." in start
    assert "Vidéo du dernier lien du match arrêtée à P2 5:04" in end, end
    assert "jusqu'à la fin de la vidéo du dernier lien." in end


def test_video_unique_inchangee():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta=_meta(False))
    start, end = _p(html, "debutVideo"), _p(html, "finVideo")
    assert ">Vidéo commencée à P1 1:40" in start and "à partir du début de la vidéo." in start
    assert ">Vidéo arrêtée à P2 5:04" in end and "jusqu'à la fin de la vidéo." in end
