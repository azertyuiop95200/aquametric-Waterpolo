"""P2-515 : feuille de totaux — fautes personnelles PAR PÉRIODE de la joueuse (export de l'appli « fautes_perso_p1 »…)
lues : propres à la joueuse (pas de total d'équipe, ni comparatif), plus de fautes sur les périodes qu'au total = ligne
refusée (moins : accepté, une période sans colonne peut cacher des fautes), réimport de l'export de l'appli à l'identique."""
from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files, render_html, team_totals, teams_csv, to_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def test_period_fouls_read_shown_not_totalled():
    ignored = []
    rows, errors = _parse("equipe,joueuse,buts,fautes_personnelles,fautes_perso_p1,fautes_perso_p3,fautes_perso_p5\n"
                          "Granville,4,1,3,1,1,1\nGranville,5,0,1,,1,\nLille,7,2,0,0,0,0\n", ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["fautes_perso_p5"] == 1 and "fautes_perso_p1" not in by[("A", "5")]
    assert "fautes_perso_p1" not in team_totals(rows)["A"]  # propre à la joueuse : jamais de total d'équipe
    html = render_html(rows, NAMES)
    assert "F. perso. P1" in html and "F. perso. prol. 1" in html
    assert "P1" not in teams_csv(rows, NAMES).split("\n")[0]
    again, err = _parse(to_csv(rows))  # enregistrement relu à l'identique
    assert not err and {(r["equipe"], r["joueur"]): r for r in again} == by


def test_more_period_fouls_than_total_refused():
    rows, errors = _parse("equipe,joueuse,buts,fautes_personnelles,fautes_perso_p1,fautes_perso_p2\n"
                          "Granville,4,1,1,1,1\nGranville,6,1,2,1,\n")
    assert [r["joueur"] for r in rows] == ["6"]  # 1 + 0 connue ≤ 2 : acceptée (période sans case : inconnue)
    assert any("2 fautes personnelles sur les périodes pour 1 au total" in e for e in errors), errors
    rows, errors = _parse("equipe,joueuse,buts,fautes_perso_p1\nGranville,4,1,x\n")
    assert not rows and any("entier" in e for e in errors), errors
