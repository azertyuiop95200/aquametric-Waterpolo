"""P1-601 : résultats du match entier (chaîne) — une partie en échec, en cours ou supprimée était sautée SANS sa durée :
les actions des parties suivantes reculaient dans la chronologie (écart avec le rapport du match, et instants faux dans
la vidéo d'un match du site rattaché au match local)."""
import csv
import json
import threading

from match_chain import build
from tests.test_local_match_report import local_web  # noqa: F401 - fixture
from tests.test_match_chain import _quarter


def test_build_keeps_missing_part_duration(tmp_path):
    _quarter(tmp_path / "q1", flip=False)
    _quarter(tmp_path / "q3", flip=True)
    out = tmp_path / "match"
    r = build([{"label": "Q1", "dir": str(tmp_path / "q1"), "duration_s": 10, "start_s": 0.0},
               {"label": "Q3", "dir": str(tmp_path / "q3"), "duration_s": 10, "start_s": 22.0}], out, "Jaunes", "Bleus")
    ev = list(csv.DictReader(open(out / "evenements.csv", encoding="utf-8"), delimiter=";"))
    assert [float(e["t_debut_s"]) for e in ev] == [5.0, 27.0]
    assert r["duree_s"] == 20 and r["fin_s"] == 32           # temps filmé analysé ≠ fin dans le match


def test_local_match_chain_starts_follow_the_report(local_web, tmp_path, monkeypatch):  # noqa: F811
    from tests.test_tracking3d_v1 import _synth
    import local_start_routes as ls
    import match_chain
    import tracking3d_routes as tr
    client, factory, started = local_web
    vids = []
    for q, sec in (("Q1", 3), ("Q2", 4), ("Q3", 5)):
        src = _synth(tmp_path / q, seconds=sec)
        p = tmp_path / "match" / f"GWP {q}.mp4"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((src / "video.mp4").read_bytes())
        vids.append(str(p))
    r = client.post("/analyser/local", data={"video_path": vids}, follow_redirects=False)
    mid = int(r.headers["location"].rsplit("/", 1)[1])
    q1, q2, q3 = started
    with factory() as db:
        for jid, status in ((q1, "done"), (q2, "error"), (q3, "done")):
            job = db.get(tr.Tracking3DJob, jid)
            res = tr._dir(job) / "resultats"
            res.mkdir(parents=True, exist_ok=True)
            (res / "resume.json").write_text(json.dumps({"duree_s": job.duration_s, "joueuses": []}), encoding="utf-8")
            (res / "evenements.csv").write_text("type;equipe;t_debut_s\ntir;A;1.0\n", encoding="utf-8")
            job.status = status
        db.commit()
        durations = [db.get(tr.Tracking3DJob, i).duration_s for i in started]
    specs = []
    monkeypatch.setattr(match_chain, "build", 
                        lambda spec, out, *a, **k: out.mkdir(parents=True, exist_ok=True) or specs.append(spec) or {})
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    for t in threading.enumerate():
        if t.name == f"match-chain-{mid}":
            t.join(10)
    assert [s["label"] for s in specs[0]] == ["Q1", "Q3"]
    q3_start = specs[0][1]["start_s"]
    assert q3_start == round(durations[0] + durations[1], 3)          # la durée de Q2 (en échec) est gardée
    report_q3 = [e["t_match_s"] for e in data["timeline"] if e["partie"] == "Q3"]
    assert report_q3 == [round(q3_start + 1.0, 1)]                    # même instant que le rapport du match
    stamp = json.loads((ls.chain_dir(ls.LocalMatch(id=mid)) / "fichiers.json").read_text(encoding="utf-8")) \
        if (ls.chain_dir(ls.LocalMatch(id=mid)) / "fichiers.json").exists() else None
    assert stamp == {"v": 3, "fichiers": [q1, q3], "debuts_s": [0.0, q3_start]}


def test_grouping_refuses_analyses_with_other_teams(local_web, tmp_path):  # noqa: F811
    """P3-602 : regrouper deux analyses aux équipes inversées attribuait les actions à la mauvaise équipe."""
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    client, factory, started = local_web
    for q, sec in (("Q1", 3), ("Q2", 4)):
        src = _synth(tmp_path / q, seconds=sec)
        p = tmp_path / "m" / f"{q}.mp4"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((src / "video.mp4").read_bytes())
        client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    with factory() as db:
        j2 = db.get(tr.Tracking3DJob, started[1])
        pj = json.loads(j2.params_json)
        pj["team_a_color"], pj["team_b_color"] = pj["team_b_color"], pj["team_a_color"]
        j2.params_json = json.dumps(pj)
        j2.team_a_name, j2.team_b_name = j2.team_b_name, j2.team_a_name
        db.commit()
    r = client.post("/analyser/match/regrouper", data={"job_id": started}, follow_redirects=False)
    assert r.status_code == 400 and "mêmes équipes" in r.json()["detail"]
    with factory() as db:
        j2 = db.get(tr.Tracking3DJob, started[1])
        pj = json.loads(j2.params_json)
        pj["team_a_color"], pj["team_b_color"] = pj["team_b_color"], pj["team_a_color"]
        j2.params_json = json.dumps(pj)
        j2.team_a_name, j2.team_b_name = j2.team_b_name, j2.team_a_name
        db.commit()
    assert client.post("/analyser/match/regrouper", data={"job_id": started}, follow_redirects=False).status_code == 303
