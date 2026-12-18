"""P2-608 : retirer une partie d'un match local (analyse ajoutée par erreur) sans supprimer son analyse.

Avant : seule la suppression de l'analyse existait (P1-600), qui la retirait de Tracking 3D ET laissait une partie
« supprimée » qui garde sa durée dans la chronologie — impossible de corriger un mauvais regroupement."""
from urllib.parse import unquote

from tests.test_local_match_deleted_part_p1_600 import _finish, _two_parts
from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def test_removed_part_leaves_match_but_analysis_is_kept(local_web, tmp_path):  # noqa: F811
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    q1, q2 = started
    _finish(factory, tr, q1, 1.0)
    _finish(factory, tr, q2, 1.0)
    page = client.get(f"/analyser/match/{mid}").text
    assert 'id="lmParts"' in page and f'action="/analyser/match/{mid}/retirer"' in page
    card = page[page.index('id="lmParts"'):]
    assert "onsubmit=\"return confirm(this.dataset.confirm)\"" in card and "reste dans Tracking 3D" in card

    r = client.post(f"/analyser/match/{mid}/retirer", data={"job_id": str(q1)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/analyser/match/{mid}"
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert [q["job_id"] for q in data["quarters"]] == [q2]
    assert data["complete"] and not any("supprimée" in w for w in data["warnings"])
    # la partie retirée ne compte plus dans la chronologie : le tir de Q2 est au début du match
    assert [e["t_match_s"] for e in data["timeline"]] == [1.0]
    # l'analyse existe toujours, et le match est de nouveau proposé pour la rajouter
    assert client.get(f"/tracking-3d/jobs/{q1}").status_code == 200
    assert 'id="lmAddPart"' in client.get(f"/analyser/match/{mid}").text
    # double clic : rien d'autre ne bouge
    client.post(f"/analyser/match/{mid}/retirer", data={"job_id": str(q1)}, follow_redirects=False)
    assert [q["job_id"] for q in client.get(f"/analyser/match/{mid}/donnees.json").json()["quarters"]] == [q2]


def test_last_analysis_cannot_be_removed_and_deleted_part_by_position(local_web, tmp_path):  # noqa: F811
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    q1, q2 = started
    _finish(factory, tr, q2, 1.0)
    with factory() as db:
        db.get(tr.Tracking3DJob, q1).status = "error"
        db.commit()
    assert client.post(f"/tracking-3d/jobs/{q1}/delete", follow_redirects=False).status_code == 303
    # partie « supprimée » (P1-600) : retirée par sa position, la chronologie n'a plus de trou
    page = client.get(f"/analyser/match/{mid}").text
    assert '<input type="hidden" name="position" value="0">' in page
    r = client.post(f"/analyser/match/{mid}/retirer", data={"job_id": "", "position": "0"}, follow_redirects=False)
    assert r.headers["location"] == f"/analyser/match/{mid}"
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert [q["job_id"] for q in data["quarters"]] == [q2] and data["complete"]
    # dernière analyse : refus en français, rien retiré
    r = client.post(f"/analyser/match/{mid}/retirer", data={"job_id": str(q2)}, follow_redirects=False)
    assert r.headers["location"].startswith("/analyser?erreur=")
    assert "supprimer le match" in unquote(r.headers["location"])
    assert len(client.get(f"/analyser/match/{mid}/donnees.json").json()["quarters"]) == 1
    # position qui ne désigne pas une partie supprimée / match d'un autre : refus
    r = client.post(f"/analyser/match/{mid}/retirer", data={"position": "0"}, follow_redirects=False)
    assert "Partie introuvable" in unquote(r.headers["location"])
    assert client.post("/analyser/match/999/retirer", data={"job_id": str(q2)}).status_code == 404


def test_parts_can_be_reordered_and_timeline_follows(local_web, tmp_path):  # noqa: F811
    """P2-609 : l'ordre des noms de fichiers n'est pas toujours celui du match : monter / descendre une partie."""
    import tracking3d_routes as tr
    client, factory, started = local_web
    mid = _two_parts(client, tmp_path)
    q1, q2 = started
    _finish(factory, tr, q1, 1.0)
    _finish(factory, tr, q2, 2.0)
    with factory() as db:
        d2 = db.get(tr.Tracking3DJob, q2).duration_s
    page = client.get(f"/analyser/match/{mid}").text
    card = page[page.index('id="lmParts"'):]
    assert card.count(f'action="/analyser/match/{mid}/deplacer"') == 2  # Q1 « Descendre », Q2 « Monter »
    r = client.post(f"/analyser/match/{mid}/deplacer", data={"position": "1", "sens": "haut"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/analyser/match/{mid}")
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert [q["job_id"] for q in data["quarters"]] == [q2, q1]
    # le tir de Q1 vient maintenant après toute la durée de Q2
    by_part = {e["partie"]: e["t_match_s"] for e in data["timeline"]}
    assert by_part == {"Q2": 2.0, "Q1": round(d2 + 1.0, 1)}
    # hors limites / sens inconnu : rien ne bouge
    for pos, sens in (("0", "haut"), ("1", "bas"), ("0", "x"), ("7", "bas")):
        client.post(f"/analyser/match/{mid}/deplacer", data={"position": pos, "sens": sens})
    assert [q["job_id"] for q in client.get(f"/analyser/match/{mid}/donnees.json").json()["quarters"]] == [q2, q1]
    assert client.post("/analyser/match/999/deplacer", data={"position": "0", "sens": "bas"}).status_code == 404
