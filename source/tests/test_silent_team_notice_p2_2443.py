"""P2-2443 (sonde 684) : codage d'une seule équipe (aucune action de Brest codée). Les listes disent « Brest : aucune action
codée, score non mesuré » (P1-318), mais le bandeau « Statistiques codées ou importées » affichait « score codé 1 – 0 » et
« 0 / 0 » pour Brest, et report.json exportait un score de Brest à 0 (un 0 supposé)."""
import json
import re
import uuid

from tests.test_team_matches_record_p2_266 import ONE_SIDE, WIN


def _match(content):
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                    data={"team_name": f"Lyon {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Brest"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_equipe_sans_action_non_mesuree_dans_bandeau_et_json():
    client, mid = _match(ONE_SIDE)
    t = _text(client.get(f"/matches/{mid}/report").text)
    assert "(Brest : aucune action codée, score non mesuré)" in t, t
    assert "non mesuré (aucune action codée)" in t and "0 / 0" not in t, t
    data = json.loads(client.get(f"/matches/{mid}/report.json").text)["coded_stats"]
    assert data["score"]["B"] is None and data["score"]["A"] == 1, data
    assert data["equipes_sans_action"] == ["Brest"], data
    assert data["shots_by_team"][1]["goals"] is None and data["shots_by_team"][1]["shots"] is None, data


def test_codage_des_deux_equipes_sans_mention():
    client, mid = _match(WIN)
    assert "data-silent-team" not in client.get(f"/matches/{mid}/report").text
    data = json.loads(client.get(f"/matches/{mid}/report.json").text)["coded_stats"]
    assert data["score"] == {"A": 2, "B": 1} and "equipes_sans_action" not in data, data


def test_rapports_disent_l_equipe_sans_action_p2_2444():
    """P2-2444 : rapport statistique, page résultat et rapport exporté donnaient « Lyon 1 – 0 Brest » sans dire que Brest n'a
    aucune action codée (extrait court : les chiffres restent 0, P1-245 ; ils ne sont pas mesurés pour autant)."""
    client, mid = _match(ONE_SIDE)
    stats = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="equipeSansAction"' in stats and "Brest : aucune action codée dans ce codage" in _text(stats)
    for path in ("/analysis/result", "/analysis/report.html"):
        t = client.get(f"/matches/{mid}{path}").text
        assert 'id="silentTeams"' in t, path
        assert "Brest : aucune action codée dans ce codage (extrait d’une seule équipe ?) — son 0 n’est pas un score mesuré ; le score 1 – 0" in _text(t), path
    client, mid = _match(WIN)
    assert 'id="equipeSansAction"' not in client.get(f"/matches/{mid}/statistiques").text
    assert 'id="silentTeams"' not in client.get(f"/matches/{mid}/analysis/result").text
