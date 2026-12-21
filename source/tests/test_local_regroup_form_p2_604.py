"""P2-604 : regroupement d'analyses en un match depuis la page d'accueil du logiciel local (route sans bouton avant)."""
from urllib.parse import unquote

from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def _two_videos(client, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    out = _synth(tmp_path, seconds=3)
    paths = []
    for name in ("Q2.mp4", "Q1.mp4"):
        p = tmp_path / "m" / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((out / "video.mp4").read_bytes())
        paths.append(p)
    # importées séparément : deux matchs d'un fichier chacun
    for p in paths:
        client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)


def test_home_page_offers_regroup_form(local_web, tmp_path):  # noqa: F811
    client, factory, started = local_web
    _two_videos(client, tmp_path)
    page = client.get("/analyser").text
    assert 'action="/analyser/match/regrouper"' in page and "Regrouper en un match" in page
    for jid in started:
        assert f'name="job_id" value="{jid}"' in page


def test_regroup_form_refusal_comes_back_in_french(local_web, tmp_path):  # noqa: F811
    client, factory, started = local_web
    _two_videos(client, tmp_path)
    r = client.post("/analyser/match/regrouper", data={"retour": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser?erreur=")
    assert "Choisir au moins une analyse" in unquote(r.headers["location"])
    # même vidéo deux fois : refus P1-295 affiché sur la page, pas en JSON
    r = client.post("/analyser/match/regrouper", data={"retour": "1", "job_id": started}, follow_redirects=False)
    assert r.status_code == 303 and "Q1.mp4" in unquote(r.headers["location"])
    # appel direct (API) : code 400 inchangé
    assert client.post("/analyser/match/regrouper", data={}).status_code == 400


def test_regroup_form_success_orders_parts(local_web, tmp_path):  # noqa: F811
    from tests.test_tracking3d_v1 import _synth
    client, factory, started = local_web
    for i, (name, sec) in enumerate((("Q2.mp4", 4), ("Q1.mp4", 3))):
        out = _synth(tmp_path / f"s{i}", seconds=sec)
        p = tmp_path / "m" / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((out / "video.mp4").read_bytes())
        client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    r = client.post("/analyser/match/regrouper", data={"retour": "1", "job_id": started}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser/match/")
    data = client.get(r.headers["location"] + "/donnees.json").json()
    assert [q["label"] for q in data["quarters"]] == ["Q1", "Q2"]


def test_regrouping_same_analyses_twice_opens_existing_match(local_web, tmp_path):  # noqa: F811
    """P3-605 : regrouper deux fois les mêmes analyses ne crée pas de match en double."""
    from tests.test_tracking3d_v1 import _synth
    from local_start_routes import LocalMatch
    client, factory, started = local_web
    for i, (name, sec) in enumerate((("Q1.mp4", 3), ("Q2.mp4", 4))):
        out = _synth(tmp_path / f"s{i}", seconds=sec)
        p = tmp_path / "m" / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((out / "video.mp4").read_bytes())
        client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    first = client.post("/analyser/match/regrouper", data={"retour": "1", "job_id": started}, follow_redirects=False)
    again = client.post("/analyser/match/regrouper", data={"retour": "1", "job_id": list(reversed(started))},
                        follow_redirects=False)
    assert again.headers["location"] == first.headers["location"]
    with factory() as db:
        assert db.query(LocalMatch).count() == 3        # 2 matchs d'un fichier + 1 regroupé, pas 4
