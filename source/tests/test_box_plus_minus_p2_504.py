"""P2-504 : feuille de totaux — +/- par joueuse (export de l'appli « plus_moins », « +/- », « ± ») lu comme entier
SIGNÉ, affiché par joueuse, conservé à l'enregistrement, jamais additionné en total d'équipe ni comparé."""
from analytics.app_bridge import team_aliases
from analytics.box_score import comparison_html, from_csv, parse_files, render_html, team_totals, teams_csv, to_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None, name="f.csv"):
    return parse_files([(name, text)], aliases=ALIASES, ignored=ignored)


def test_app_export_plus_moins_read_signed():
    ignored = []
    text = ("equipe,joueuse,minutes,plus_moins,buts,tirs\n"
            "Granville,4,24:00,+3,2,5\nGranville,5,20:00,-2,0,1\nGranville,6,,0,0,0\nGranville,7,,−1,1,1\n"
            "Granville,8,,-,0,0\n")
    rows, errors = _parse(text, ignored, "statistiques_joueuses.csv")
    assert not errors, errors
    assert [r.get("plus_moins") for r in rows] == [3, -2, 0, -1, None]
    assert not any("plus_moins" in i for i in ignored), ignored


def test_plus_minus_never_summed_nor_compared():
    rows, _ = _parse("Equipe,Bonnet,Buts,+/-\nGranville,4,2,+3\nGranville,5,1,-4\nLille,7,1,+1\n")
    assert "plus_moins" not in team_totals(rows)["A"]
    assert "+/-" not in comparison_html(rows, NAMES) and "plus_moins" not in teams_csv(rows, NAMES)
    html = render_html(rows, NAMES)
    assert "<th>+/-</th>" in html and "<td>+3</td>" in html and "<td>-4</td>" in html
    assert "<td><b>-1</b></td>" not in html  # aucun total d'équipe inventé (3 - 4)
    assert "pas de total d'équipe" in html


def test_plus_minus_symbol_header_and_bad_cell():
    rows, errors = _parse("Equipe,Bonnet,Buts,±\nGranville,4,2,+2\nGranville,5,1,x\n")
    assert rows[0]["plus_moins"] == 2 and [r["joueur"] for r in rows] == ["4"]
    assert any("entier signé" in e for e in errors), errors


def test_plus_minus_round_trip_and_two_files():
    rows, errors = parse_files([("buts.csv", "Equipe,Bonnet,Buts\nGranville,4,2\n"),
                                ("pm.csv", "Equipe,Bonnet,Exclusions,+/-\nGranville,4,1,-1\n")], aliases=ALIASES)
    assert not errors and rows[0]["plus_moins"] == -1 and rows[0]["buts"] == 2
    again = from_csv(to_csv(rows))
    assert again[0]["plus_moins"] == -1 and again[0]["buts"] == 2
    rows, errors = parse_files([("a.csv", "Equipe,Bonnet,Buts,+/-\nGranville,4,2,+1\n"),
                                ("b.csv", "Equipe,Bonnet,Exclusions,+/-\nGranville,4,1,+2\n")], aliases=ALIASES)
    assert any("+/- 1 / 2" in e for e in errors), errors


def test_plus_minus_alone_is_not_a_box_sheet_column_count():
    from analytics.box_score import is_box_score
    assert not is_box_score("Equipe,Bonnet,+/-\nGranville,4,+1\n")
