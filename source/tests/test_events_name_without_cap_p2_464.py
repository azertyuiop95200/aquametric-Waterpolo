"""P2-464 : journal d'actions importé avec une colonne bonnet ET une colonne nom ; bonnet vide / « - » / « ? » et nom
écrit : le nom était effacé (but compté sans buteuse, joueuse absente du tableau). Maintenant la joueuse est désignée
par son nom, comme dans un fichier sans colonne bonnet ; bonnet et nom tous deux non relevés : joueuse inconnue."""
from analytics.app_bridge import merge_csv_files


def _rows(text):
    out, parsed, errors, _ = merge_csv_files([("f.csv", text)])
    return [dict(zip(out.splitlines()[0].split(","), line.split(","))) for line in out.splitlines()[1:]], errors


def test_name_kept_when_cap_not_noted():
    rows, errors = _rows("periode,chrono,equipe,joueur,nom,type,issue\n1,7:00,A,-,Dupont,tir,but\n"
                         "1,6:00,A,,Martin,tir,but\n1,5:00,A,?,?,tir,but\n1,4:00,A,7,Petit,tir,but\n")
    assert errors == []
    assert [r["joueur"] for r in rows] == ["Dupont", "Martin", "", "7"]
    assert rows[3]["nom"] == "Petit"


def test_goalkeeper_name_kept_when_cap_not_noted():
    rows, _ = _rows("periode,chrono,equipe,joueur,type,issue,gardienne,nom_gardienne\n1,7:00,A,7,tir,arret,-,Leroy\n")
    assert rows[0]["gardienne"] == "Leroy"
