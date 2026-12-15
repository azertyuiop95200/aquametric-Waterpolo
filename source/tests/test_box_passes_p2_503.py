"""P2-503 : feuille de totaux — passes, passes réussies, passes reçues (export de l'appli « passes » / « passes_reussies »
/ « passes_recues ») lues, affichées, contrôlées (réussies ≤ passes) et comparées au codage quand il nomme la passeuse.
« Passes » seul reste NON LU (toutes passes ou décisives ?) sauf si la feuille a aussi « passes réussies » ou
« passes décisives » (ambiguïté levée)."""
from analytics.app_bridge import team_aliases
from analytics.box_score import compare_with_coding, parse_files, render_html

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None, name="f.csv"):
    return parse_files([(name, text)], aliases=ALIASES, ignored=ignored)


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


def test_app_players_export_reimported_reads_passes():
    header = "equipe,joueuse,minutes,buts,tirs,passes_decisives,passes,passes_reussies,passes_recues\n"
    ignored = []
    rows, errors = _parse(header + "Granville,4,,2,5,1,12,9,7\n", ignored, "statistiques_joueuses.csv")
    assert not errors, errors
    r = rows[0]
    assert (r["passes_tot"], r["passes_reussies"], r["passes_recues"], r["passes_dec"]) == (12, 9, 7, 1)
    assert not any("passes" in i.lower() for i in ignored), ignored
    html = render_html(rows, NAMES)
    assert "Passes réussies" in html and "Passes reçues" in html


def test_lone_passes_header_stays_unread():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,Passes\nGranville,4,2,6\n", ignored)
    assert not errors and "passes_tot" not in rows[0] and "passes_dec" not in rows[0]
    assert any("« Passes »" in i for i in ignored), ignored


def test_passes_with_assists_column_is_total():
    rows, errors = _parse("Equipe,Bonnet,Buts,Passes,Passes décisives\nGranville,4,2,6,1\n")
    assert not errors and rows[0]["passes_tot"] == 6 and rows[0]["passes_dec"] == 1


def test_more_completed_than_passes_refused():
    rows, errors = _parse("Equipe,Bonnet,Buts,Passes,Passes réussies\nGranville,4,2,3,5\nGranville,5,1,4,4\n")
    assert [r["joueur"] for r in rows] == ["5"]
    assert any("5 passes réussies pour 3 passes" in e for e in errors), errors


CODED = ("periode,chrono,equipe,joueur,joueur2,type,issue\n"
         "1,7:00,A,4,,tir,but\n1,6:30,A,4,5,passe,reussie\n1,6:00,A,4,,passe,ratee\n1,4:00,B,7,,tir,but\n")


def test_coding_comparison_on_passes():
    sheet = "Equipe,Bonnet,Buts,Passes,Passes réussies,Passes reçues\nGranville,4,1,2,1,0\nGranville,5,0,,,4\nLille,7,1,9,9,\n"
    rows, _ = _parse(sheet)
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert not any("passe" in m for m in msgs), msgs  # accord ; passes reçues jamais comparées ; Lille non codée
    rows, _ = _parse(sheet.replace("Granville,4,1,2,1,0", "Granville,4,1,3,1,0"))
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert any("3 passes sur la feuille, 2 dans le codage" in m for m in msgs), msgs
    assert not any("Lille" in m for m in msgs), msgs
