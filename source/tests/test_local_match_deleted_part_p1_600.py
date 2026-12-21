"""P1-600 : supprimer l'analyse d'une partie (ex. Q2) d'un match local laissait son numéro dans le match. La partie
disparaissait sans un mot du rapport, les parties suivantes reculaient dans la chronologie, et une base qui réutilise
le numéro (SQLite après suppression de la dernière ligne) intégrait en silence une AUTRE vidéo au match."""
import json

import pytest

from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def _two_parts(client, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    vids = []
    for q, sec in (("Q1", 3), ("Q2", 4)):
        src = _synth(tmp_path / q, seconds=sec)
        p = tmp_path / "match" / f"GWP {q}.mp4"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((src / "video.mp4").read_bytes())
        vids.append(str(p))
    r = client.post("/analyser/local", data={"video_path": vids}, follow_redirects=False)
    return int(r.headers["location"].rsplit("/", 1)[1])


def _finish(factory, tr, job_id, t_event):
    with factory() as db:
        job = db.get(tr.Tracking3DJob, job_id)
        res = tr._dir(job) / "resultats"
        res.mkdir(parents=True, exist_ok=True)
        (res / "resume.json").write_text(json.dumps({"duree_s": job.duration_s, "joueuses": []}), encoding="utf-8")
        (res / "evenements.csv").write_text(f"type;equipe;t_debut_s\ntir;A;{t_event}\n", encoding="utf-8")
        job.status = "done"
        db.commit()


def test_deleted_part_is_named_and_keeps_its_place_in_the_timeline(local_web, tmp_path):  # noqa: F811
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    q1, q2 = started
    _finish(factory, tr, q1, 1.0)
    _finish(factory, tr, q2, 1.0)
    with factory() as db:
        d1 = db.get(tr.Tracking3DJob, q1).duration_s
    before = client.get(f"/analyser/match/{mid}/donnees.json").json()
    t_q2 = [e["t_match_s"] for e in before["timeline"] if e["partie"] == "Q2"]
    assert t_q2 == [round(d1 + 1.0, 1)]

    page = client.get(f"/tracking-3d/jobs/{q1}").text
    form = page[page.index('id="t3dDelete"'):]
    form = form[:form.index(">")]
    assert "Elle est une partie du match" in form and "incomplet" in form
    assert client.post(f"/tracking-3d/jobs/{q1}/delete", follow_redirects=False).status_code == 303

    after = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert after["total"] == 2 and not after["complete"]
    assert [q["label"] for q in after["quarters"]] == ["Q1", "Q2"]
    assert after["quarters"][0]["status"] == "deleted" and after["quarters"][0]["job_id"] is None
    assert any("Q1 : analyse supprimée" in w for w in after["warnings"])
    # Q2 garde sa place : son tir reste après la durée de Q1
    assert [e["t_match_s"] for e in after["timeline"] if e["partie"] == "Q2"] == t_q2
    html = client.get(f"/analyser/match/{mid}").text
    assert "Supprimée" in html and "/tracking-3d/jobs/None" not in html
    assert "· 1 fichier</span>" in client.get("/analyser").text.split("<h1>Mes matchs")[1]
    # P0-887 : pages du logiciel local (rapport complet, vérifications, 3D) avec une partie supprimée : pas d'erreur 500
    for page in ("verifier", "rapport-complet", "codage.csv", "reconstitution-3d", "relire-fins-attaque"):
        assert client.get(f"/analyser/match/{mid}/{page}").status_code == 200, page


def test_reused_number_never_joins_the_match(local_web, tmp_path):  # noqa: F811
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    last = started[-1]
    with factory() as db:
        db.get(tr.Tracking3DJob, last).status = "error"
        db.commit()
    assert client.post(f"/tracking-3d/jobs/{last}/delete", follow_redirects=False).status_code == 303
    with factory() as db:  # nouvelle analyse sans rapport avec le match, qui reçoit le même numéro
        job = tr.Tracking3DJob(id=last, owner_id=db.get(tr.Tracking3DJob, started[0]).owner_id, token="x",
                               mode="tracking", video_name="autre match.mp4", status="done")
        db.add(job)
        db.commit()
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert [q["job_id"] for q in data["quarters"]] == [started[0], None]
    assert data["quarters"][1]["status"] == "deleted"


def test_job_of_another_owner_is_never_read(local_web, tmp_path):  # noqa: F811
    pytest.importorskip("fastapi")
    import local_start_routes as ls
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    with factory() as db:
        db.get(tr.Tracking3DJob, started[1]).owner_id = 999
        db.commit()
        assert len(ls.match_data(db, db.get(ls.LocalMatch, mid))["quarters"]) == 1
