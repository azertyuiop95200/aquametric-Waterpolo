"""P3-2416 (sonde du passage 681, `sonde_youtube_capture.py --parties 2 --xlsx classeur --feuilles mt-ecart`) : avis d'import
« Feuille de totaux : points à vérifier : totaux du match = somme des feuilles des deux mi-temps » — une note de lecture donnée
comme un point à vérifier."""
import uuid

MT1 = "Equipe;Bonnet;Buts;Tirs\nGranville;4;2;2\nLille;9;0;0\n"
MT2 = "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nLille;9;1;1\n"


def test_entete_neutre_pour_la_note_de_somme_des_mi_temps():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("MT1.csv", MT1.encode(), "text/csv")),
                                                ("files", ("MT2.csv", MT2.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "somme des feuilles des deux mi-temps" in page
    assert "Feuille de totaux : notes de lecture et points à vérifier" in page
    assert "<b>Feuille de totaux : points à vérifier</b>" not in page
