"""P3-1690 (sonde du passage 609 : vidéo en deux fichiers qui se recouvrent, arrêtée en P1, tableaux de totaux par équipe
P1–P4 + feuilles par joueuse) : la section « Tableau de totaux par équipe importé » disait « P2 : … Lille 1 but au tableau
d'équipes de P2, non codé(s) (aucune action codée dans cette période) » alors que la section des feuilles, juste en dessous,
disait « P2 non filmée, vidéo arrêtée en P1 ». Désormais dit aussi pour le tableau d'équipes (comme P3-1642 / P3-1661)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EVENTS = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"},
          {"periode": 1, "type": "tir", "issue": "but", "equipe": "B"}]
SHEET = {"A": {"buts": 2}, "B": {"buts": 1}, "verifier": [],
         "periodes": {1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}


def _section(video_end):
    import html as _h
    from match_stats_routes import _team_sheet_section
    return _h.unescape(_team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 1, "B": 1}, EVENTS, video_end=video_end))


def test_periode_du_tableau_non_filmee_dite():
    html = _section({"period": 1, "clock": 20, "second": 180.0, "later_periods": [2, 3, 4]})
    assert ("P2 : Granville 1 but au tableau d'équipes de P2, non codé(s) (aucune action codée dans cette période : "
            "P2 non filmée, vidéo arrêtée en P1)") in html, html


def test_periode_pas_encore_capturee_dite():
    end = {"period": 1, "clock": 20, "second": 180.0, "later_periods": [2, 3, 4], "uncaptured_parts": [2]}
    html = _section(end)
    assert "P2 pas encore mesurée" in html and "non filmée" not in html, html


def test_inchange_sans_arret_connu():
    html = _section(None)
    assert ("P2 : Granville 1 but au tableau d'équipes de P2, non codé(s) (aucune action codée dans cette période)"
            in html), html


def test_buts_sans_joueuse_dits_dans_la_section_p3_1691():
    """P3-1691 (même sonde, `--doublon xml --feuilles juste --tableaux mt-ecart`) : match codé, feuille par joueuse 2 – 1,
    tableau d'équipes 3 – 1 : « Score final 3 – 1 (tableau d'équipes importé) » en tête, mais nulle part sur la page que la
    feuille par joueuse n'en compte que 2 (l'avis P2-1210 n'est affiché que sans codage)."""
    import html as _h
    from analytics import team_sheet
    from match_stats_routes import _team_sheet_section
    sheet = {"A": {"buts": 3}, "B": {"buts": 1}, "verifier": [], "mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}
    rows = [{"equipe": "A", "numero": "4", "buts": 1}, {"equipe": "A", "numero": "7", "buts": 1},
            {"equipe": "B", "numero": "9", "buts": 1}]
    html = _h.unescape(_team_sheet_section(sheet, ("Granville", "Lille"), {"A": 2, "B": 1}, EVENTS, box_rows=rows))
    assert ("Buts : Granville 3 dans le tableau, 2 sur la feuille par joueuse (1 but de cette équipe sans joueuse sur la "
            "feuille)") in html, html
    # ailleurs (comparatif de la feuille, page résultat) : inchangé, l'avis P2-1210 le dit déjà
    assert team_sheet.box_gaps(sheet, rows, {"A": "Granville", "B": "Lille"}) == []
