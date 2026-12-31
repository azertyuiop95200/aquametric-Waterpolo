"""P2-2442 (sonde 684) : codage arrêté avant la fin (périodes 2, 3, 4 sans action). Le bandeau « Statistiques codées ou
importées » (rapport coach, tactique, page du match, intelligence…) disait « score codé 1 – 0 » comme un résultat, le
report.json ne le disait pas non plus, et la bibliothèque de matchs ne disait ni « partiel » ni « à vérifier »."""
import json
import re
import uuid

from tests.test_report_saves_checks_p1_2411 import BAD
from tests.test_team_matches_record_p2_266 import PARTIAL, WIN


def _import(client, content, team=None, opponent=None):
    team = team or f"Lyon {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", content.replace("Granville", team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": opponent or f"Brest {uuid.uuid4().hex[:4]}"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_bandeau_et_json_disent_le_codage_partiel():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _import(client, PARTIAL)
    for path in (f"/matches/{mid}/report", f"/matches/{mid}/tactics"):
        t = _text(client.get(path).text)
        assert "partiel : périodes 2, 3, 4 sans aucune action codée" in t, path
    data = json.loads(client.get(f"/matches/{mid}/report.json").text)
    assert data["coded_stats"]["periodes_non_codees"] == [2, 3, 4], data["coded_stats"]
    lib = client.get("/analysis-library").text
    assert "partiel : périodes 2, 3, 4 non codées" in _text(lib)


def test_codage_complet_sans_mention():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _import(client, WIN)
    assert "data-partial" not in client.get(f"/matches/{mid}/report").text
    assert "periodes_non_codees" not in json.loads(client.get(f"/matches/{mid}/report.json").text)["coded_stats"]
    assert "data-partial" not in client.get("/analysis-library").text


def test_bibliotheque_dit_le_score_a_verifier():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    _import(client, BAD, team=f"Granville {uuid.uuid4().hex[:6]}", opponent="Lille")
    assert "data-score-doubt" in client.get("/analysis-library").text
