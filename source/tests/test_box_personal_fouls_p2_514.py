"""P2-514 : feuille de totaux — fautes personnelles par joueuse lues (export de l'appli « fautes_personnelles »,
« Personal fouls ») : avant, colonne « non lue ». Lues telles quelles, ⛔ à 3 ou plus, jamais comparées au codage ;
les colonnes par période (« fautes_perso_p1 »…) restent signalées non lues ; « Fautes » / « Fouls » seuls : non lus."""
from analytics.app_bridge import team_aliases
from analytics.box_score import compare_with_coding, parse_files, render_html, teams_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def test_personal_fouls_read_and_shown():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,Exclusions,Fautes personnelles\nGranville,4,2,3,3\nGranville,5,0,1,\n"
                          "Lille,7,1,1,1\n", ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["fautes_perso"] == 3 and "fautes_perso" not in by[("A", "5")]  # vide = non renseignée
    html = render_html(rows, NAMES)
    assert "Fautes perso." in html and "3 ⛔" in html and "1 ⛔" not in html
    assert "Fautes personnelles,3,1" in teams_csv(rows, NAMES)


def test_headers_and_period_columns():
    for header in ("Personal fouls", "fautes_personnelles", "Faute personnelle"):
        rows, errors = _parse(f"Equipe,Bonnet,Buts,{header}\nGranville,4,2,2\n")
        assert not errors and rows[0]["fautes_perso"] == 2, header
    ignored = []
    rows, _ = _parse("equipe,joueuse,buts,fautes_personnelles,fautes_perso_p1,fautes_perso_p2\nGranville,4,1,2,1,1\n",
                     ignored)
    assert rows[0]["fautes_perso"] == 2
    assert not ignored, ignored  # P2-515 : colonnes par période désormais lues (avant : listées non lues)
    assert rows[0]["fautes_perso_p1"] == 1 and rows[0]["fautes_perso_p2"] == 1


def test_personal_fouls_never_compared_with_coding():
    from analytics.events import load_events
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,4:00,B,7,tir,but\n"
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes personnelles\nGranville,4,1,2\nLille,7,1,3\n")
    assert not any("perso" in m for m in compare_with_coding(rows, load_events(coded)[0], NAMES))
