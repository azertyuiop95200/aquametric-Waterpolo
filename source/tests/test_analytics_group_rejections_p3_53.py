"""P3-53 : rejets identiques d'un fichier regroupés pour l'affichage (compte des lignes inchangé côté route)."""
from analytics.app_bridge import group_rejections, merge_csv_files, team_aliases


def test_home_away_rejections_grouped_per_team_word():
    csv = "periode,chrono,equipe,joueur,type,issue\n" + "".join(
        f"1,{7 - i}:00,{'Home' if i % 2 else 'Away'},5,tir,but\n" for i in range(7))
    _, parsed, errors, _ = merge_csv_files([("m.csv", csv)], aliases=team_aliases('Granville', 'Nice'))
    assert parsed == [] and len(errors) == 7
    grouped = group_rejections(errors)
    assert len(grouped) == 2
    assert grouped[0].startswith("m.csv, 4 lignes (2, 4, 6, 8) : équipe « Away »")
    assert grouped[1].startswith("m.csv, 3 lignes (3, 5, 7) : équipe « Home »")
    assert all('jamais deviné' in g for g in grouped)


def test_small_or_distinct_rejections_unchanged_and_long_lists_elided():
    few = ["a.csv, ligne 2 : type inconnu", "a.csv, ligne 5 : type inconnu", "b.csv : fichier vide"]
    assert group_rejections(few) == few
    other_file = ["a.csv, ligne 2 : x", "b.csv, ligne 2 : x", "a.csv, ligne 3 : y"]
    assert group_rejections(other_file) == other_file
    many = [f"a.csv, ligne {n} : x" for n in range(2, 9)]
    assert group_rejections(many) == ["a.csv, 7 lignes (2, 3, 4, 5…) : x"]
