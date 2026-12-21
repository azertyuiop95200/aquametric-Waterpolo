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


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


CODED = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,4,tir,but\n1,6:00,A,4,duel,gagne\n1,5:00,A,4,duel,perdu\n1,4:00,B,7,tir,but\n")


def test_coding_comparison_on_duels_p2_501():
    from analytics.box_score import compare_with_coding
    rows, _ = _parse("Equipe,Bonnet,Buts,Duels,Duels gagnés\nGranville,4,1,2,1\nLille,7,1,,\n")
    assert compare_with_coding(rows, _events(CODED), NAMES) == []
    rows, _ = _parse("Equipe,Bonnet,Buts,Duels,Duels gagnés\nGranville,4,1,3,2\nLille,7,1,5,3\n")
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert any("3 duels sur la feuille, 2 dans le codage" in m for m in msgs), msgs
    assert any("2 duels gagnés sur la feuille, 1 dans le codage" in m for m in msgs), msgs
    assert not any("Lille" in m and "duel" in m for m in msgs), msgs  # aucun duel codé pour Lille : non comparé


def test_singular_wording_p2_501():
    from analytics.box_score import compare_with_coding
    rows, _ = _parse("Equipe,Bonnet,Buts,Duels gagnés\nGranville,4,1,0\n")
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert any("0 duel gagné sur la feuille, 1 dans le codage" in m for m in msgs), msgs
