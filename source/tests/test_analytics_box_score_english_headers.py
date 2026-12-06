"""P2-116 : en-têtes anglais longs d'une feuille de totaux lus ; les ambigus restent listés non lus."""
from analytics import box_score

READ = {
    "Penalties drawn": "penalties_obtenus", "Exclusions earned": "excl_provoquees", "Kick outs drawn": "excl_provoquees",
    "Ejections drawn": "excl_provoquees", "Sprints won": "sprints", "Lost balls": "pertes", "Ball losses": "pertes",
    "Time played": "minutes", "Saves made": "arrets", "Field blocks": "contres",
}


def test_long_english_headers_are_read():
    for header, stat in READ.items():
        rows, errors = box_score.parse_files([("f.csv", f"Team;Cap;{header}\nA;5;3\n")])
        assert errors == [], header
        assert rows[0][stat] == 3, header


def test_ambiguous_english_headers_are_not_read():
    for header in ("Kickouts", "Ejections", "Blocked shots", "Offensive fouls"):
        rows, errors = box_score.parse_files([("f.csv", f"Team;Cap;Goals;{header}\nA;5;1;3\n")])
        assert errors == [] and set(rows[0]) == {"equipe", "joueur", "nom", "buts"}, header
