"""P2-502 : feuille de totaux — relances de la gardienne (export de l'appli « relances » / « relances_reussies ») lues,
affichées, contrôlées (réussies ≤ relances) et comparées au codage quand il nomme la gardienne qui relance."""
from analytics.app_bridge import team_aliases
from analytics.box_score import compare_with_coding, parse_files, render_html

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text):
    return parse_files([("f.csv", text)], aliases=ALIASES)


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


def test_outlets_read_shown_and_checked():
    rows, errors = _parse("Equipe,Bonnet,Buts,Relances,Relances réussies\nGranville,1,0,8,6\nGranville,2,0,2,3\n")
    assert [r["joueur"] for r in rows] == ["1"] and rows[0]["relances_reussies"] == 6
    assert any("3 relances réussies pour 2 relances" in e for e in errors), errors
    assert "Relances réussies" in render_html(rows, NAMES)
    rows, errors = _parse("equipe,joueuse,buts,relances,relances_reussies\nGranville,1,0,4,4\n")
    assert not errors and rows[0]["relances"] == 4


CODED = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,4,tir,but\n1,6:00,A,1,relance,reussie\n1,5:00,A,1,relance,ratee\n1,4:00,B,7,tir,but\n")


def test_coding_comparison_on_outlets():
    rows, _ = _parse("Equipe,Bonnet,Buts,Relances,Relances réussies\nGranville,1,0,2,1\nGranville,4,1,,\nLille,7,1,3,3\n")
    assert compare_with_coding(rows, _events(CODED), NAMES) == []
    rows, _ = _parse("Equipe,Bonnet,Buts,Relances,Relances réussies\nGranville,1,0,3,1\nGranville,4,1,,\nLille,7,1,3,3\n")
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert msgs == ["Granville #1 : 3 relances sur la feuille, 2 dans le codage."] or \
        any("3 relances sur la feuille, 2 dans le codage" in m for m in msgs), msgs
    assert not any("Lille" in m for m in msgs), msgs
