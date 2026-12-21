"""P2-694 : suivi sur une plage sans joueuse (temps mort, plan vide) -> raison chiffrée et marche à suivre, au lieu du
seul « Pas assez de têtes pour apprendre les couleurs d'équipe. » (constaté passage 382 : calibration automatique
réussie, puis échec incompréhensible pour l'utilisateur sur la page /suivi)."""
import pytest

pytest.importorskip("cv2")

import analytics.pipeline as pipeline
from tests import synthetic_pool_video as sv


def test_empty_range_explains_why_and_what_to_do(tmp_path, monkeypatch):
    video = tmp_path / "vide.avi"
    sv.render(video, duration_s=4.0, fps=5)
    monkeypatch.setattr(pipeline, "detect", lambda frame: [])       # aucune tête dans l'eau
    with pytest.raises(ValueError) as exc:
        pipeline.run(str(video), sv.calibration(), step_s=0.5)
    msg = str(exc.value)
    assert "0 tête(s) exploitable(s)" in msg and "image(s) analysée(s)" in msg and "au moins 4" in msg
    assert "plage de jeu" in msg and "plan large" in msg
    assert "Pas assez de têtes pour apprendre" not in msg


def test_players_present_still_tracked(tmp_path):
    video = tmp_path / "jeu.avi"
    sv.render(video, duration_s=4.0, fps=5)
    res = pipeline.run(str(video), sv.calibration(), step_s=0.5)
    assert res["frames"] and any(f["players"] for f in res["frames"])
