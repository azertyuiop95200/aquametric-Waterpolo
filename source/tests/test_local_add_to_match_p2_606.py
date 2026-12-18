"""P2-606 : ajouter une analyse déjà lancée à un match local existant, depuis la page de l'analyse."""
import json
from urllib.parse import unquote

from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def _import(client, tmp_path, name, seconds, team_a=None):
    from tests.test_tracking3d_v1 import _synth
    out = _synth(tmp_path / f"s_{name}", seconds=seconds)
    p = tmp_path / "m" / name
    p.parent.mkdir(exist_ok=True)
    p.write_bytes((out / "video.mp4").read_bytes())
    data = {"video_path": [str(p)]}
    if team_a:
        data["team_a_name"] = team_a
    r = client.post("/analyser/local", data=data, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser/match/"), r.headers.get("location")
    return int(r.headers["location"].rsplit("/", 1)[1]), p


def test_add_analysis_to_existing_match_takes_its_place_in_file_order(local_web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    client, factory, started = local_web
    m_q2, _ = _import(client, tmp_path, "Q2.mp4", 4)
    _import(client, tmp_path, "Q1.mp4", 3)
    q2_job, q1_job = started
    # la page de l'analyse Q1 propose le match de Q2 (et nomme son propre match)
    page = client.get(f"/tracking-3d/jobs/{q1_job}").text
    assert 'id="t3dAddLocalMatch"' in page and f'<option value="{m_q2}">' in page
    assert "Partie du match" in page
    r = client.post("/analyser/match/ajouter", data={"match_id": str(m_q2), "job_id": q1_job}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/analyser/match/{m_q2}"
    data = client.get(f"/analyser/match/{m_q2}/donnees.json").json()
    assert [q["label"] for q in data["quarters"]] == ["Q1", "Q2"]  # Q1 avant Q2 : chronologie juste
    # double clic : aucune partie en double
    client.post("/analyser/match/ajouter", data={"match_id": str(m_q2), "job_id": q1_job}, follow_redirects=False)
    data = client.get(f"/analyser/match/{m_q2}/donnees.json").json()
    assert [q["label"] for q in data["quarters"]] == ["Q1", "Q2"]
    # le match qui contient déjà l'analyse n'est plus proposé
    page = client.get(f"/tracking-3d/jobs/{q1_job}").text
    assert f'<option value="{m_q2}">' not in page


def test_add_refusals_come_back_in_french(local_web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    client, factory, started = local_web
    m1, p1 = _import(client, tmp_path, "Q1.mp4", 3)
    _import(client, tmp_path, "Q2.mp4", 4, team_a="Autre club")
    q1_job, q2_job = started

    def refused(data):
        r = client.post("/analyser/match/ajouter", data=data, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/analyser?erreur="), r.headers["location"]
        return unquote(r.headers["location"])

    assert "Choisir le match" in refused({"match_id": "", "job_id": q2_job})
    assert "pas les mêmes équipes" in refused({"match_id": str(m1), "job_id": q2_job})
    # même vidéo (copie dans un autre dossier) : refus P1-295
    copy = tmp_path / "autre" / "Q1.mp4"
    copy.parent.mkdir()
    copy.write_bytes(p1.read_bytes())
    m_copy = client.post("/analyser/local", data={"video_path": [str(copy)]}, follow_redirects=False)
    copy_job = started[-1]
    assert "Q1.mp4" in refused({"match_id": str(m1), "job_id": copy_job})
    data = client.get(f"/analyser/match/{m1}/donnees.json").json()
    assert len(data["quarters"]) == 1  # rien ajouté
    assert client.post("/analyser/match/ajouter", data={"match_id": "999", "job_id": q2_job}).status_code == 404
    assert client.post("/analyser/match/ajouter", data={"match_id": str(m1), "job_id": 999}).status_code == 404
    assert m_copy.status_code == 303


def test_add_form_hidden_outside_local_software(local_web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "0")
    client, factory, started = local_web
    _import(client, tmp_path, "Q2.mp4", 4)
    _import(client, tmp_path, "Q1.mp4", 3)
    assert 'id="t3dAddLocalMatch"' not in client.get(f"/tracking-3d/jobs/{started[1]}").text


def test_match_report_offers_compatible_analyses_only(local_web, tmp_path, monkeypatch):  # noqa: F811
    """P2-607 : le rapport du match propose les analyses compatibles (mêmes équipes) qui n'en font pas partie."""
    client, factory, started = local_web
    m1, _ = _import(client, tmp_path, "Q1.mp4", 3)
    _import(client, tmp_path, "Q2.mp4", 4)
    _import(client, tmp_path, "Q3.mp4", 5, team_a="Autre club")
    q1_job, q2_job, q3_job = started
    page = client.get(f"/analyser/match/{m1}").text
    assert 'id="lmAddPart"' in page and 'action="/analyser/match/ajouter"' in page
    assert f'<option value="{q2_job}">Q2.mp4</option>' in page
    assert f'<option value="{q3_job}">' not in page and f'<option value="{q1_job}">' not in page
    r = client.post("/analyser/match/ajouter", data={"match_id": str(m1), "job_id": q2_job}, follow_redirects=False)
    assert r.headers["location"] == f"/analyser/match/{m1}"
    assert 'id="lmAddPart"' not in client.get(f"/analyser/match/{m1}").text


def test_add_accepted_while_whole_match_is_computing(local_web, tmp_path, monkeypatch):  # noqa: F811
    """P2-610 : le calcul du match entier démarre dès l'ouverture de la page du match ; l'ajout d'une partie était
    refusé pendant ce calcul (bouton inutilisable juste après l'ouverture). Il est accepté, le calcul suivant porte
    sur la nouvelle liste."""
    import local_start_routes as lsr
    client, factory, started = local_web
    m1, _ = _import(client, tmp_path, "Q1.mp4", 3)
    _import(client, tmp_path, "Q2.mp4", 4)
    q1_job, q2_job = started
    monkeypatch.setattr(lsr, "_CHAIN_RUNNING", {m1})
    r = client.post("/analyser/match/ajouter", data={"match_id": str(m1), "job_id": q2_job}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/analyser/match/{m1}", unquote(r.headers["location"])
    data = client.get(f"/analyser/match/{m1}/donnees.json").json()
    assert [q["label"] for q in data["quarters"]] == ["Q1", "Q2"]
