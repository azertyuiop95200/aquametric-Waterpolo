"""P1-700 (passage 384) : parcours COMPLET sans aucune simulation — import réel d'une vidéo (POST /matches), suivi
lancé depuis la page Suivi (calibration automatique réelle, détection et suivi réels), puis rapport statistique.
Vidéo synthétique à vérité connue : décor + ligne d'eau (``synthetic_autocalib_video``) et 12 joueuses
(``synthetic_pool_video.trajectories``). Au pas 1 s, la « distance suivie » de chaque équipe doit être celle des
trajectoires vraies (avant P1-700 : 36 m pour 42 m, une image manquée retirait une piste entière)."""
import json
import re
import uuid
from pathlib import Path

import pytest

pytest.importorskip("cv2")


def test_import_track_and_report_without_any_simulation(tmp_path):
    import tracking_routes as tr
    from db import SessionLocal
    from tests import synthetic_autocalib_video as av
    from tests import synthetic_pool_video as pv
    from tests.test_tracking_routes import _client

    duration, fps = 12.0, 5.0
    players = pv.trajectories(duration, fps)
    video = tmp_path / "match.mp4"
    av.render(video, duration_s=duration, fps=fps, players=players)

    client = _client()
    r = client.post("/matches", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "category": "Women"},
                    files={"video_file": ("match.mp4", video.read_bytes(), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])

    assert client.post(f"/matches/{match_id}/suivi/lancer", data={"pas_s": "1"},
                       follow_redirects=False).status_code == 303
    status = client.get(f"/api/matches/{match_id}/suivi").json()
    assert status["status"] == "done", status

    with SessionLocal() as db:
        data = json.loads(Path(tr._row(db, match_id).result_path).read_text(encoding="utf-8"))
    assert data["quality"]["moy_joueuses_par_image"] >= 11
    assert data["quality"]["erreur_calibration_mesurable"] is False     # jamais présenté comme contrôlé (P1-340)
    assert len(data["tracks"]) >= 12

    truth = sum(pv.ground_truth_distance(p[::int(fps)]) for (team, _n), p in players.items() if team == "A")
    report = client.get(f"/matches/{match_id}/statistiques").text
    shown = [int(m) for m in re.findall(r"distance suivie \(pistes ≥10 s\)</div><div class=\"v\">(\d+) m", report)]
    assert len(shown) == 2, shown
    for d in shown:                         # mêmes trajectoires pour les deux équipes (~42 m chacune)
        assert abs(d - truth) <= 0.1 * truth, (shown, truth)
    assert "à vérifier" in report
