"""P3-596 : page « Analyse du lien » (/matches/{id}/url-analysis, tag rapide pendant le visionnage) : types d'événements
affichés en anglais (« Goal », « Shot On Target », « Pass Complete »…), décision « Pauvre », contrat « good/neutral/poor »."""
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from tests.test_tactics_link_routes import _client, _match


def test_quick_tag_labels_are_french():
    client = _client()
    match_id = _match(client)
    page = client.get(f"/matches/{match_id}/url-analysis")
    assert page.status_code == 200
    html = page.text
    select = html[html.index('name="event_type"'):]
    select = select[:select.index("</select>")]
    labels = dict(re.findall(r'<option value="(\w+)">([^<]+)</option>', select))
    assert labels["goal"] == "But" and labels["shot_on_target"] == "Tir cadré arrêté"
    assert labels["pass_complete"] == "Passe réussie" and labels["exclusion_earned"] == "Exclusion provoquée"
    assert not any(re.search(r"\b(Shot|Pass|Goal|Turnover|Won|Lost|Complete)\b", v) for v in labels.values())
    assert "Pauvre" not in html and '<option value="poor">Mauvaise</option>' in html
    assert "good/neutral/poor" not in html
