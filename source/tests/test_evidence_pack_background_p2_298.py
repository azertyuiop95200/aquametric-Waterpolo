"""P2-298 : « Max séquences » (POST /analysis/evidence-pack) découpait dans la requête jusqu'à ~230 extraits / images
(plusieurs minutes). Au-delà de quelques-uns : tâche de fond, et la page résultat dit « en préparation »."""
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _setup(monkeypatch, n_targets):
    from fastapi.testclient import TestClient
    from main import app
    import analysis_product_routes as apr
    import services.deep_analysis_sequences as deep
    import services.analysis_product as ap
    from db import SessionLocal
    from models import Match

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2298-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    name = f"p2298_{uuid.uuid4().hex[:8]}.mp4"
    Path(apr.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    (Path(apr.UPLOAD_DIR) / name).write_bytes(b"video")
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", name
        db.commit()
    targets = [deep._target(kind="score_change", second=10.0 + 20 * i, title="But", summary="À vérifier",
                            confidence=0.5) for i in range(n_targets)]
    monkeypatch.setattr(deep, "collect_sequence_targets", lambda db, match, max_total=72: list(targets))
    made = []

    def create(source, out_dir, second, **kw):
        fname = f"p2298_{uuid.uuid4().hex}.bin"
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / fname).write_bytes(b"x")
        made.append(fname)
        return SimpleNamespace(filename=fname, mime_type="video/mp4", start_second=second - 2, end_second=second + 3)
    for module in (deep, ap):
        monkeypatch.setattr(module, "create_clip", create)
        monkeypatch.setattr(module, "create_screenshot", create)
    started = []
    monkeypatch.setattr(apr, "_start_media_job", lambda mid, work: started.append((mid, work)) or True)
    return client, match_id, made, started


def test_many_missing_media_go_to_background(monkeypatch):
    import analysis_product_routes as apr
    client, match_id, made, started = _setup(monkeypatch, n_targets=5)  # 5 clips + 15 images
    r = client.post(f"/matches/{match_id}/analysis/evidence-pack", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/analysis/result#sequences")
    assert made == [] and [mid for mid, _ in started] == [match_id]
    # Le travail de fond découpe bien tout ce qui manque.
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        started[0][1](db, db.get(Match, match_id))
    assert len(made) == 20


def test_few_missing_media_are_cut_inline(monkeypatch):
    client, match_id, made, started = _setup(monkeypatch, n_targets=1)  # 1 clip + 3 images
    r = client.post(f"/matches/{match_id}/analysis/evidence-pack", follow_redirects=False)
    assert r.status_code == 303 and started == [] and len(made) == 4


def test_result_page_says_media_in_preparation(monkeypatch):
    import analysis_product_routes as apr
    client, match_id, _, _ = _setup(monkeypatch, n_targets=0)
    sentence = "en cours de préparation sur le serveur"
    assert sentence not in client.get(f"/matches/{match_id}/analysis/result").text
    apr._EXPORT_MEDIA_RUNNING.add(match_id)
    try:
        assert sentence in client.get(f"/matches/{match_id}/analysis/result").text
    finally:
        apr._EXPORT_MEDIA_RUNNING.discard(match_id)
