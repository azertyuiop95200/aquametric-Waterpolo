"""P2-523 : codage modifié hors ligne SANS ajout (action corrigée ou supprimée) : au retour sur la page, la version de
l'appareil n'était proposée que si elle comptait PLUS d'actions → correction perdue sans rien dire. Maintenant la
révision de base est mémorisée : même révision côté serveur = toute modification non enregistrée est proposée, puis
enregistrée si l'utilisateur accepte."""
import json
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2523-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _run(client, match_id, stored, accept=True):
    from playwright.sync_api import sync_playwright

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            resp = client.post(path, content=req.post_data_buffer or b"",
                               headers={k: v for k, v in req.headers.items() if k.lower() in ("content-type", "accept")})
        else:
            resp = client.get(path)
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        key = f"aquametric_codage_{match_id}"
        page.add_init_script(f"try{{localStorage.setItem({json.dumps(key)}, {json.dumps(json.dumps(stored))})}}catch(e){{}}")
        page.route("**/*", handle)
        dialogs, errors = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def on_dialog(d):
            dialogs.append((d.type, d.message))
            d.accept() if accept else d.dismiss()
        page.on("dialog", on_dialog)
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(2500)  # enregistrement différé de 1,5 s
        info = page.inner_text("#saveinfo")
        browser.close()
    assert not errors, errors
    return [m for t, m in dialogs if t == "confirm"], info


def _server_events(client, match_id):
    return client.get(f"/api/matches/{match_id}/codage").json()["events"]


def _base(client, match_id):
    j = client.get(f"/api/matches/{match_id}/codage").json()
    return j["events"], j.get("revision")


def test_offline_correction_same_length_is_offered_and_saved():
    try:
        import playwright  # noqa: F401
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    events, rev = _base(client, match_id)
    assert isinstance(rev, int)
    edited = [dict(e) for e in events]
    edited[1]["issue"] = "but"  # arrêt corrigé en but, même nombre d'actions
    confirms, info = _run(client, match_id, {"parts": "", "ev": edited, "sync": None, "dirty": True, "rev": rev})
    assert confirms and "Un codage non enregistré existe" in confirms[0] and "corrigées ou supprimées" in confirms[0]
    assert "enregistré" in info, info
    assert [e["issue"] for e in _server_events(client, match_id)] == ["but", "but"]


def test_offline_deletion_offered_and_refusal_keeps_server_coding():
    try:
        import playwright  # noqa: F401
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    events, rev = _base(client, match_id)
    confirms, _ = _run(client, match_id, {"parts": "", "ev": events[:1], "sync": None, "dirty": True, "rev": rev},
                       accept=False)
    assert confirms and "1 action, contre 2 enregistrées" in confirms[0]
    assert len(_server_events(client, match_id)) == 2


def test_local_copy_from_older_revision_with_same_length_not_offered():
    """Le serveur a reçu un enregistrement depuis (révision différente) : la copie locale n'est proposée que si elle est
    plus longue (comportement d'avant), pour ne pas écraser un codage fait ailleurs."""
    try:
        import playwright  # noqa: F401
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    events, rev = _base(client, match_id)
    edited = [dict(e) for e in events]
    edited[0]["joueur"] = "8"
    confirms, _ = _run(client, match_id, {"parts": "", "ev": edited, "sync": None, "dirty": True, "rev": rev - 1})
    assert not confirms
    assert [e["joueur"] for e in _server_events(client, match_id)] == ["3", "9"]
