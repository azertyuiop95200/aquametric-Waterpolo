"""P2-2441 (sonde 684) : un codage arrêté avant la fin (périodes 2, 3, 4 sans action) est « partiel : périodes 2, 3, 4 non
codées » sur la fiche équipe (P2-267), mais « Vos matchs », l'historique, « Reprendre une analyse » et « Mon équipe »
donnaient son score « 1 – 0 » comme un résultat."""
import re
import uuid

from tests.test_team_matches_record_p2_266 import PARTIAL, WIN


def _client_with(content):
    from tests.test_agent_import_pipeline import _client
    client = _client()
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": f"Brest {uuid.uuid4().hex[:4]}"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_codage_partiel_dit_dans_toutes_les_listes():
    client = _client_with(PARTIAL)
    for path in ("/matches", "/analysis-history", "/dashboard", "/my-team"):
        r = client.get(path)
        assert "data-partial" in r.text, path
        assert "partiel : périodes 2, 3, 4 non codées" in _text(r.text), path


def test_codage_complet_sans_mention():
    client = _client_with(WIN)
    for path in ("/matches", "/dashboard", "/my-team"):
        assert "data-partial" not in client.get(path).text, path
