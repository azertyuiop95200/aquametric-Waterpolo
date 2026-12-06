"""P2-114 : en-têtes français longs d'une feuille de totaux."""
from analytics import box_score


def test_long_french_headers_are_read():
    text = ("Equipe;Bonnet;Nom;Buts marqués;Tirs tentés;Pertes de balle;Penalties provoqués;Temps joué\n"
            "A;7;Dupont;2;4;1;1;20:00\n")
    ignored = []
    rows, errors = box_score.parse_files([("f.csv", text)], ignored=ignored)
    assert errors == [] and ignored == []
    assert rows == [{"equipe": "A", "joueur": "7", "nom": "Dupont", "buts": 2, "tirs": 4, "penalties_obtenus": 1,
                     "pertes": 1, "minutes": 20.0}]


def test_ambiguous_french_header_stays_unread_and_listed():
    # « Exclusions subies » : commises ou provoquées ? jamais deviné.
    text = "Equipe;Bonnet;Buts;Exclusions subies\nA;7;2;1\n"
    ignored = []
    rows, errors = box_score.parse_files([("f.csv", text)], ignored=ignored)
    assert "exclusions" not in rows[0] and "excl_provoquees" not in rows[0]
    assert ignored and "Exclusions subies" in ignored[0]
