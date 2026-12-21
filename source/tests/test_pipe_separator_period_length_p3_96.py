"""P3-96 : fichier de stats séparé par « | » (export de base de données, tableau copié d'un wiki) lu comme une seule
colonne et refusé « colonnes obligatoires absentes ». P3-97 : durée de période « 8 min » refusée avec un message sur
le CHRONO (« chrono '8 min' illisible »), qui renvoyait à la mauvaise colonne."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import sniff_delimiter
from analytics.events import parse_period_length


def test_pipe_separator_detected_only_when_it_dominates():
    assert sniff_delimiter("periode|chrono|equipe|joueur|type|issue\n1|7:00|A|4|tir|but\n") == "|"
    # un « | » dans un libellé ne change pas le séparateur
    assert sniff_delimiter("periode,chrono,equipe,note\n") == ","
    assert sniff_delimiter("periode;chrono;equipe;note a|b\n") == ";"
    assert sniff_delimiter("a|b,c,d\n") == ","


def test_pipe_separated_file_is_imported():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p396-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    text = "periode|chrono|equipe|joueur|type|issue\n1|7:00|Lyon|4|tir|but\n1|6:10|Nice|9|tir|arrêt\n"
    r = client.post("/stats/import/new", files=[("files", ("match.txt", text.encode(), "text/plain"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "colonnes obligatoires absentes" not in page
    csv_out = client.get(r.headers["location"].split("?")[0] + "_equipes.csv").text
    assert "Buts,1,0" in csv_out and "Tirs,1,1" in csv_out


@pytest.mark.parametrize("value,expected", [("8 min", 480), ("7 minutes", 420), ("6mn", 360), ("5'", 300),
                                            ("480 s", 480), ("420s", 420), ("7", 420), ("7:00", 420), ("420", 420),
                                            ("7,5", 450), ("", None)])
def test_period_length_with_units(value, expected):
    assert parse_period_length(value) == expected


def test_unreadable_period_length_message_names_the_duration():
    with pytest.raises(ValueError) as exc:
        parse_period_length("huit")
    assert "durée de période illisible « huit »" in str(exc.value) and "chrono" not in str(exc.value)
    with pytest.raises(ValueError, match="entre 2 et 15 min"):
        parse_period_length("20 min")
