"""P3-599 : « Début de la 2e mi-temps » repris d'un suivi précédent était tronqué à la seconde (`|int`, champ
`step="1"`) : 1 234,6 s devenait 1 234 s, et relancer sans y toucher décalait le changement de côté (lacune notée au
passage 346). Valeur reprise à 0,01 s près, champ décimal."""
import json
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from db import SessionLocal
from match_stats_models import MatchTracking
from tests.test_tracking_relaunch_settings_p3_593 import _form, _value
from tests.test_tracking_routes import _client, _match


def _tracking(match_id, halftime):
    with SessionLocal() as db:
        from models import Match
        m = db.get(Match, match_id)
        row = db.query(MatchTracking).filter_by(match_id=match_id).first()
        if row is None:
            row = MatchTracking(match_id=match_id, owner_id=m.owner_id, status="done", progress=100)
            db.add(row)
        row.calibration_json = json.dumps({"auto": True, "attaque_A": "droite", "pas_s": 0.5, "mi_temps_s": halftime})
        db.commit()


def test_halftime_keeps_decimals(tmp_path, monkeypatch):
    import tracking_routes as tr
    monkeypatch.setattr(tr, "run_tracking", lambda match_id: None)
    client = _client()
    match_id = _match(client, True, tmp_path)
    _tracking(match_id, 1234.6)
    form = _form(client.get(f"/matches/{match_id}/suivi").text)
    assert _value(form, "mi_temps_s") == "1234.6"
    field = form[form.index('name="mi_temps_s"'):]
    assert 'step="any"' in field[:field.index(">")]
    _tracking(match_id, 10800.25)   # match long : pas de troncature à 6 chiffres significatifs
    assert _value(_form(client.get(f"/matches/{match_id}/suivi").text), "mi_temps_s") == "10800.25"
    _tracking(match_id, 900)        # entier : affiché sans « .0 »
    assert _value(_form(client.get(f"/matches/{match_id}/suivi").text), "mi_temps_s") == "900"
    _tracking(match_id, None)
    assert _value(_form(client.get(f"/matches/{match_id}/suivi").text), "mi_temps_s") == ""
