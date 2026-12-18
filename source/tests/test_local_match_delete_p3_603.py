"""P3-603 : un match local (regroupement de plusieurs fichiers) ne pouvait pas être supprimé ; supprimé, un match du
site rattaché à ce match entier ne doit jamais retomber sur un AUTRE match local qui réutiliserait son numéro."""
from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def test_delete_local_match_keeps_analyses_and_detaches_site_link(local_web, tmp_path):  # noqa: F811
    from tests.test_tracking3d_v1 import _synth
    import local_start_routes as ls
    import tracking3d_routes as tr
    from match_stats_models import MatchTacticsLink
    client, factory, started = local_web
    src = _synth(tmp_path / "q1", seconds=3)
    p = tmp_path / "m" / "GWP Q1.mp4"
    p.parent.mkdir()
    p.write_bytes((src / "video.mp4").read_bytes())
    r = client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    mid = int(r.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/analyser/match/{mid}").text
    form = page[page.index('id="lmDelete"'):]
    assert 'onsubmit="return confirm(this.dataset.confirm)"' in form[:form.index(">")]
    with factory() as db:
        MatchTacticsLink.__table__.create(bind=db.get_bind(), checkfirst=True)
        owner = db.get(ls.LocalMatch, mid).owner_id
        db.add(MatchTacticsLink(match_id=1, owner_id=owner, job_id=started[0], local_match_id=mid))
        db.commit()
    (ls.chain_dir(ls.LocalMatch(id=mid))).mkdir(parents=True, exist_ok=True)
    r = client.post(f"/analyser/match/{mid}/supprimer", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser?ok=")
    with factory() as db:
        assert db.get(ls.LocalMatch, mid) is None
        assert db.get(tr.Tracking3DJob, started[0]) is not None             # analyse du fichier gardée
        link = db.query(MatchTacticsLink).one()
        assert link.local_match_id is None and link.job_id == started[0]
    assert not ls.chain_dir(ls.LocalMatch(id=mid)).parent.exists()
    assert client.get(f"/analyser/match/{mid}").status_code == 404
    assert "supprimé" in client.get(r.headers["location"]).text


def test_delete_accepted_while_whole_match_is_computing(local_web, tmp_path, monkeypatch):  # noqa: F811
    """P3-611 : le calcul du match entier démarre à l'ouverture de la page ; « Supprimer ce match » répondait alors un
    409 en JSON brut. La suppression est acceptée et le calcul, une fois fini, n'abandonne aucun dossier orphelin."""
    import threading
    import local_start_routes as ls
    import match_chain
    import tracking3d_routes as tr
    from tests.test_local_match_deleted_part_p1_600 import _finish, _two_parts
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    for j in started:
        _finish(factory, tr, j, 1.0)
    go, entered = threading.Event(), threading.Event()

    def slow_build(spec, d, a, b):
        entered.set()
        go.wait(20)
        d.mkdir(parents=True, exist_ok=True)
        (d / "tactique.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(match_chain, "build", slow_build)
    client.get(f"/analyser/match/{mid}")                       # l'ouverture de la page lance le calcul
    assert entered.wait(10) and mid in ls._CHAIN_RUNNING
    r = client.post(f"/analyser/match/{mid}/supprimer", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser?ok="), r.text
    go.set()
    for t in threading.enumerate():
        if t.name == f"match-chain-{mid}":
            t.join(10)
    assert mid not in ls._CHAIN_RUNNING and mid not in ls._CHAIN_DELETED
    assert not ls.chain_dir(ls.LocalMatch(id=mid)).parent.exists()
