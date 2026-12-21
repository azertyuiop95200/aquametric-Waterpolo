"""P3-697 / P1-698 : qualité du suivi vidéo lisible dans le rapport statistique (libellés français, oui / non, virgule)
et vidéo en plusieurs fichiers : l'écart de calibration automatique n'est jamais présenté comme « mesurable »
(repères projetés depuis la caméra trouvée, cf. P1-340), constaté passage 383 (« erreur_calibration_mesurable True »)."""
import json
from pathlib import Path

import pytest

pytest.importorskip("cv2")

from analytics.report import _tq_label, _tq_value


def test_labels_and_values_are_readable():
    assert _tq_label("images_perdues") == "Images perdues (caméra non retrouvée)"
    assert _tq_label("cle_inconnue") == "Cle inconnue"
    assert _tq_value("erreur_calibration_mesurable", True) == "oui"
    assert _tq_value("erreur_calibration_mesurable", False) == "non"
    assert _tq_value("separation_couleurs", 42.363) == "42,4"
    assert _tq_value("erreur_calibration_m", 0.0234) == "0,02"
    assert _tq_value("tailles_clusters", [479, 481]) == "479 / 481"
    assert _tq_value("erreur_calibration_m", None) == "non mesuré"


def test_multi_part_auto_calibration_is_not_called_measurable(tmp_path, monkeypatch):
    import tracking_routes as tr
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from models import Match
    from services.video_parts import manifest_path
    from tests import synthetic_pool_video as sv
    from tests.test_tracking_routes import _client, _match

    client = _client()
    match_id = _match(client, True, tmp_path)
    with SessionLocal() as db:
        video = UPLOAD_DIR / db.get(Match, match_id).video_path
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": [
        {"index": 1, "name": "q1.avi", "offset": 0.0, "duration": 6.0},
        {"index": 2, "name": "q2.avi", "offset": 6.0, "duration": 6.0}]}), encoding="utf-8")
    import cv2
    import numpy as np
    base = sv.calibration()["points"]
    H = cv2.getPerspectiveTransform(np.float32([p[2:] for p in base]), np.float32([p[:2] for p in base]))
    extra = [[*map(float, cv2.perspectiveTransform(np.float32([[[x, y]]]), H)[0, 0]), x, y]
             for x, y in ((12.5, 0.0), (12.5, 20.0), (5.0, 0.0))]
    points = base + extra       # 7 repères (calibration automatique réelle : repères projetés, plus de 4)
    monkeypatch.setattr(tr, "auto_points", lambda video, pool, start_s=0.0, end_s=None, duration_s=0.0:
                        (start_s, points, {"methode": "automatique (test)", "erreur_m_approx": 0.02}))
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 303
    assert client.get(f"/api/matches/{match_id}/suivi").json()["status"] == "done"
    with SessionLocal() as db:
        data = json.loads(Path(tr._row(db, match_id).result_path).read_text(encoding="utf-8"))
    assert data["quality"]["erreur_calibration_mesurable"] is False
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert "Écart mesuré sur des repères indépendants</td><td>non</td>" in report
    for raw in ("images_perdues", "erreur_calibration_mesurable", "separation_couleurs", "tailles_clusters",
                "moy_joueuses_par_image", "calibration_par_partie"):
        assert raw not in report, raw
