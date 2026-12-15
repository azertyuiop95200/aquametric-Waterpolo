"""P2-498 : feuille de totaux — fautes ordinaires lues (export de l'appli « fautes_ordinaires », « Ordinary fouls »),
affichées et comparées au codage quand il nomme la fautive ; « Fautes » / « Fouls » seuls restent non lus (ambigus)."""
from analytics.app_bridge import team_aliases
from analytics.box_score import compare_with_coding, parse_files, render_html, teams_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


def test_ordinary_fouls_read_and_shown():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,2,3\nGranville,5,0,\nLille,7,1,1\n", ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["fautes_ord"] == 3 and "fautes_ord" not in by[("A", "5")]  # case vide = non renseignée
    assert "Fautes ord." in render_html(rows, NAMES)
    assert "Fautes ordinaires,3,1" in teams_csv(rows, NAMES)


def test_english_and_app_export_headers():
    for header in ("Ordinary fouls", "fautes_ordinaires", "Fautes simples"):
        rows, errors = _parse(f"Equipe,Bonnet,Buts,{header}\nGranville,4,2,3\n")
        assert not errors and rows[0]["fautes_ord"] == 3, header


def test_ambiguous_fouls_header_not_read():
    for header in ("Fautes", "Fouls", "Fautes personnelles"):
        ignored = []
        rows, _ = _parse(f"Equipe,Bonnet,Buts,{header}\nGranville,4,2,3\n", ignored)
        assert "fautes_ord" not in rows[0], header
        assert ignored, header  # colonne signalée « non lue », jamais devinée


CODED = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,4,tir,but\n1,6:00,A,4,faute,\n1,5:00,A,4,faute,\n1,4:00,B,7,tir,but\n")


def test_coding_comparison_on_fouls():
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,2\nLille,7,1,\n")
    assert compare_with_coding(rows, _events(CODED), NAMES) == []
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,3\nLille,7,1,\n")
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert any("3 fautes ord. sur la feuille, 2 dans le codage" in m for m in msgs), msgs


def test_fouls_not_compared_when_coding_has_no_named_foul():
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,2\nLille,7,1,4\n")
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,4:00,B,7,tir,but\n"
    assert not any("faute" in m for m in compare_with_coding(rows, _events(coded), NAMES))
