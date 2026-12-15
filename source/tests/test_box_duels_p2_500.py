"""P2-500 : feuille de totaux — duels et duels gagnés lus (export de l'appli « duels » / « duels_gagnes »,
« Duels won »), affichés, contrôlés (duels gagnés ≤ duels) ; avant, colonnes « non lues »."""
from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files, render_html, teams_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def test_duels_read_and_shown():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,Duels,Duels gagnés\nGranville,4,2,5,3\nLille,7,1,4,\n", ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["duels"] == 5 and by[("A", "4")]["duels_gagnes"] == 3
    assert "duels_gagnes" not in by[("B", "7")]  # case vide = non renseignée, jamais 0
    html = render_html(rows, NAMES)
    assert "Duels gagnés" in html
    assert "Duels,5,4" in teams_csv(rows, NAMES)


def test_english_and_app_export_headers():
    rows, errors = _parse("Equipe,Bonnet,Buts,duels,duels_gagnes\nGranville,4,2,5,3\n")
    assert not errors and rows[0]["duels_gagnes"] == 3
    rows, errors = _parse("Equipe,Bonnet,Buts,Duels won\nGranville,4,2,3\n")
    assert not errors and rows[0]["duels_gagnes"] == 3


def test_more_duels_won_than_duels_refused():
    rows, errors = _parse("Equipe,Bonnet,Buts,Duels,Duels gagnés\nGranville,4,2,3,5\nGranville,5,1,2,1\n")
    assert [r["joueur"] for r in rows] == ["5"]
    assert any("5 duels gagnés pour 3 duels" in e for e in errors), errors


def test_app_players_export_reimported_keeps_duels():
    from analytics.box_score import parse_files as parse
    header = "equipe,joueuse,minutes,plus_moins,buts,tirs,duels,duels_gagnes\n"
    rows, errors = parse([("statistiques_joueuses.csv", header + "Granville,4,,,2,5,6,4\n")], aliases=ALIASES)
    assert not errors and rows[0]["duels"] == 6 and rows[0]["duels_gagnes"] == 4
