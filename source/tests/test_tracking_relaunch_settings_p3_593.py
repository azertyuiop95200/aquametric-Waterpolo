"""P3-593 : « Relancer le suivi » reprend le pas d'analyse et la plage (début / fin) du suivi précédent — avant, la page
remettait toujours 0,5 s et la vidéo entière : relancer sans tout ressaisir refaisait une AUTRE analyse, sans le dire
(même famille que P1-591 : liste fermée qui écrase un réglage enregistré)."""
import json
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from db import SessionLocal
from match_stats_models import MatchTracking
from tests.test_tracking_routes import _client, _match


def _form(page):
    form = page[page.index("Réglages du suivi"):]
    return form[:form.index("</form>")]


def _selected_step(form):
    select = form[form.index('name="pas_s"'):]
    select = select[:select.index("</select>")]
    return re.findall(r'<option value="([^"]+)" selected', select)


def _value(form, name):
    m = re.search(rf'name="{name}"[^>]*value="([^"]*)"', form)
    return m.group(1) if m else None


def test_relaunch_form_keeps_previous_step_and_range(tmp_path, monkeypatch):
    import tracking_routes as tr
    monkeypatch.setattr(tr, "run_tracking", lambda match_id: None)
    client = _client()
    match_id = _match(client, True, tmp_path)
    form = _form(client.get(f"/matches/{match_id}/suivi").text)
    # premier suivi : valeurs par défaut
    assert _selected_step(form) == ["0.5"] and _value(form, "debut_s") == "0" and _value(form, "fin_s") == ""
    with SessionLocal() as db:
        assert db.query(MatchTracking).filter_by(match_id=match_id).first() is None
        from models import Match
        m = db.get(Match, match_id)
        db.add(MatchTracking(match_id=match_id, owner_id=m.owner_id, status="done", progress=100,
                             calibration_json=json.dumps({"auto": True, "attaque_A": "gauche", "attaque": {"A": "gauche", "B": "droite"}, "pas_s": 0.2,
                                                          "debut_s": 2.5, "fin_s": 9.0, "mi_temps_s": None})))
        db.commit()
    form = _form(client.get(f"/matches/{match_id}/suivi").text)
    assert _selected_step(form) == ["0.2"]
    assert _value(form, "debut_s") == "2.5" and _value(form, "fin_s") == "9"
    assert '<option value="gauche" selected>' in form
    # renvoyer le formulaire tel quel refait la même analyse
    r = client.post(f"/matches/{match_id}/suivi/lancer",
                    data={"attaque_A": "gauche", "pas_s": "0.2", "debut_s": "2.5", "fin_s": "9"},
                    follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        cal = json.loads(db.query(MatchTracking).filter_by(match_id=match_id).first().calibration_json)
    assert cal["pas_s"] == 0.2 and cal["debut_s"] == 2.5 and cal["fin_s"] == 9.0
