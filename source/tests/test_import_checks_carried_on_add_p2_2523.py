"""P2-2523 (lacune 690) : « Ajouter » un 2ᵉ fichier d'actions écrasait le journal du dernier import : les points à vérifier du
1er fichier (bonnet 4 nommé « Alice » puis « Zoe »), dont les lignes restent dans le codage, n'étaient plus rappelés sur la
page Statistiques, dans le rapport exporté ni dans le README. Ils sont repris, préfixés « import précédent (date) : »."""
from tests.test_score_column_recall_p1_2502 import _client_match, _readme

FIRST = ("periode,chrono,equipe,joueur,nom,type,issue\n1,07:00,A,4,Alice,tir,but\n2,06:30,A,4,Zoe,tir,but\n"
         "3,05:00,B,5,Carla,tir,but\n")
SECOND = "periode,chrono,equipe,joueur,type,issue\n4,03:00,B,6,tir,arret\n"


def _add(c, mid, text, name="suite.csv"):
    r = c.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
               files=[("files", (name, text.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code in (200, 303), r.text


def test_points_du_premier_fichier_gardes_apres_ajouter():
    c, mid = _client_match(FIRST)
    _add(c, mid, SECOND)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="importChecksRecall"' in page
    assert "import précédent (" in page and "nommé « Alice » puis « Zoe » — premier nom gardé" in page
    assert "« Zoe »" in _readme(c, mid)


def test_remplacer_efface_les_points_precedents():
    c, mid = _client_match(FIRST)
    r = c.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"},
               files=[("files", ("autre.csv", SECOND.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    assert "« Zoe »" not in c.get(f"/matches/{mid}/statistiques").text


def test_ordre_des_equipes_de_la_colonne_score_nomme_p3_2524():
    """P3-2524 : « buts codés 2-0 (équipe A en premier) » → « (Rouen en premier) »."""
    from tests.test_score_column_recall_p1_2502 import ACT
    c, mid = _client_match(ACT)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert "(Rouen en premier)" in page and "équipe A en premier" not in page
