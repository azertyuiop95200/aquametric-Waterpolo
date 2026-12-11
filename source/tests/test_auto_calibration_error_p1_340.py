"""P1-340 : avec la calibration AUTOMATIQUE, les repères sont projetés depuis la caméra trouvée ; l'« écart moyen » de
leur homographie valait ~0,00 m et s'affichait comme une précision (page Suivi vidéo, qualité du rapport, « erreur
0.00 m » par partie). Le banc synthétique P2-305 mesure jusqu'à ~0,8 m d'écart côté caméra. On montre désormais l'écart
d'ajustement sur la ligne d'eau du bord opposé (seule mesure réelle) et que le côté caméra n'est pas contrôlé."""
import json
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from db import SessionLocal
from models import Match
from tests import synthetic_pool_video as sv
from tests.test_tracking_routes import _client, _match


def _fake_auto(video, pool, start_s=0.0, end_s=None, duration_s=0.0):
    return start_s, sv.calibration()["points"], {"methode": "automatique (test)", "erreur_m_approx": 0.23}


def test_single_video_reports_far_side_error_not_projected_zero(tmp_path, monkeypatch):
    import tracking_routes as tr
    monkeypatch.setattr(tr, "auto_points", _fake_auto)
    client = _client()
    match_id = _match(client, True, tmp_path)
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 303
    assert client.get(f"/api/matches/{match_id}/suivi").json()["status"] == "done"
    with SessionLocal() as db:
        row = tr._row(db, match_id)
        assert row.calibration_error_m == pytest.approx(0.23)
        data = json.loads(Path(row.result_path).read_text(encoding="utf-8"))
    assert data["quality"]["erreur_calibration_m"] == pytest.approx(0.23)
    assert "côté caméra non contrôlé" in data["quality"]["precision_calibration"]
    page = client.get(f"/matches/{match_id}/suivi").text
    assert "repères projetés" not in page and "écart ~0,23 m sur la ligne d'eau du bord opposé" in page
    assert "côté caméra non contrôlé" in client.get(f"/matches/{match_id}/statistiques").text


def test_multi_part_lines_use_far_side_error(tmp_path, monkeypatch):
    import tracking_routes as tr
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import manifest_path
    monkeypatch.setattr(tr, "auto_points", _fake_auto)
    client = _client()
    match_id = _match(client, True, tmp_path)
    with SessionLocal() as db:
        video = UPLOAD_DIR / db.get(Match, match_id).video_path
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": [
        {"index": 1, "name": "q1.avi", "offset": 0.0, "duration": 6.0},
        {"index": 2, "name": "q2.avi", "offset": 6.0, "duration": 6.0}]}), encoding="utf-8")
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 303
    assert client.get(f"/api/matches/{match_id}/suivi").json()["status"] == "done"
    with SessionLocal() as db:
        data = json.loads(Path(tr._row(db, match_id).result_path).read_text(encoding="utf-8"))
    line = data["quality"]["calibration_par_partie"]
    assert "erreur 0.23 m" in line and "erreur 0.00 m" not in line, line
