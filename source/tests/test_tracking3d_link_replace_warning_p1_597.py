"""P1-597 : rattacher une analyse Tracking 3D à un match qui l'est déjà à UNE AUTRE analyse remplaçait celle-ci (et
effaçait le décalage vidéo réglé à la main) sans prévenir : la liste de la page de la tâche ne disait pas quels matchs
étaient déjà rattachés, et la page « nouvelle analyse pour ce match » parlait d'une analyse « éventuellement »
rattachée. Maintenant : analyse remplacée nommée, confirmation dans le navigateur."""
import os

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

pytest.importorskip("fastapi")

from db import SessionLocal
from match_stats_models import MatchTacticsLink
from models import Match
from tests.test_tactics_link_routes import _client, _job, _match


def _setup(tmp_path, monkeypatch, offset=None):
    client = _client()
    match_id = _match(client)
    other_match = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    old_job = _job(owner, tmp_path, monkeypatch)
    new_job = _job(owner, tmp_path, monkeypatch)
    with SessionLocal() as db:
        db.add(MatchTacticsLink(match_id=match_id, owner_id=owner, job_id=old_job, offset_s=offset))
        db.commit()
    return client, match_id, other_match, old_job, new_job


def _option(html, match_id):
    part = html[html.index('id="t3dLinkMatch"'):]
    part = part[part.index(f'<option value="{match_id}"'):]
    return part[:part.index("</option>")]


def test_link_list_names_replaced_analysis(tmp_path, monkeypatch):
    client, match_id, other_match, old_job, new_job = _setup(tmp_path, monkeypatch, offset=12.5)
    html = client.get(f"/tracking-3d/jobs/{new_job}").text
    opt = _option(html, match_id)
    assert f'data-replaces="{old_job}"' in opt and 'data-replaces-offset="1"' in opt
    assert f"déjà rattaché à l'analyse n° {old_job}" in opt and 'data-replaces-title="Q1 Granville"' in opt
    assert "data-replaces" not in _option(html, other_match)  # match libre : aucune question
    assert "confirm(" in html
    # le serveur ne change pas : la confirmation est côté navigateur, le rattachement reste possible
    r = client.post(f"/tracking-3d/jobs/{new_job}/match", data={"match_id": str(match_id)}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        from sqlalchemy import select
        link = db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.match_id == match_id))
        assert link.job_id == new_job


def test_new_analysis_for_match_names_replaced_analysis(tmp_path, monkeypatch):
    client, match_id, other_match, old_job, _ = _setup(tmp_path, monkeypatch)
    html = client.get(f"/tracking-3d?match_id={match_id}").text
    assert 'id="t3dForMatchReplaces"' in html and f"/tracking-3d/jobs/{old_job}" in html
    assert "décalage vidéo réglé sera effacé" not in html  # aucun décalage réglé : rien à perdre
    html = client.get(f"/tracking-3d?match_id={other_match}").text
    assert 'id="t3dForMatch"' in html and 't3dForMatchReplaces' not in html


def test_link_replacement_needs_confirmation_in_browser(tmp_path, monkeypatch):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id, other_match, old_job, new_job = _setup(tmp_path, monkeypatch, offset=3.0)
    html = client.get(f"/tracking-3d/jobs/{new_job}").text
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(body=""))
        dialogs, answer = [], {"ok": False}

        def on_dialog(d):
            dialogs.append(d.message)
            d.accept() if answer["ok"] else d.dismiss()
        page.on("dialog", on_dialog)
        page.set_content(html)
        submit = """id => {const f = document.getElementById('t3dLinkMatch');
            f.querySelector('select[name=match_id]').value = String(id); let prevented = null;
            f.addEventListener('submit', e => {prevented = e.defaultPrevented; e.preventDefault();}, {once: true});
            f.dispatchEvent(new Event('submit', {cancelable: true})); return prevented;}"""
        assert page.evaluate(submit, match_id) is True            # refusé : rien n'est envoyé
        assert dialogs and f"n° {old_job}" in dialogs[-1] and "décalage" in dialogs[-1]
        answer["ok"] = True
        assert page.evaluate(submit, match_id) is False           # confirmé : envoyé
        n = len(dialogs)
        assert page.evaluate(submit, other_match) is False and len(dialogs) == n  # match libre : aucune question
        browser.close()
