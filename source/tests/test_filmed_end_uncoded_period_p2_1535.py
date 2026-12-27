"""P2-1535 : vidéo arrêtée dans une période APRÈS la dernière période codée (partie Q3 ajoutée, filmée mais pas codée ;
sonde du passage 574). Avant : la page Statistiques disait seulement « P3, P4 sans aucune action codée », plus rien de
l'arrêt de la vidéo à P3 7:00 (``filmed_end`` exige que la période de fin soit codée)."""
from analytics import events as ev
from analytics.cli import filmed_end, filmed_end_uncoded, generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:21,A,4,tir,but,38\n1,6:00,B,7,tir,but,60\n2,7:00,A,4,tir,arret,100\n2,6:00,A,5,tir,but,160\n")
END = {"period": 3, "clock": 420.0, "second": 290.0, "later_periods": [4]}


def test_fin_dans_une_periode_non_codee():
    rows, _ = ev.load_events(CSV)
    assert filmed_end(END, rows, ev.PERIOD_S) is None                 # ne borne rien (inchangé)
    got = filmed_end_uncoded(END, rows)
    assert got == {"period": 3, "clock": 420.0, "last_coded": 2, "filmed_uncoded": [], "later_periods": [4]}
    assert filmed_end_uncoded({**END, "period": 2}, rows) is None    # période codée : cas P2-1468
    assert filmed_end_uncoded({**END, "clock": 0}, rows) is None
    assert filmed_end_uncoded({"period": None, "clock": 3}, rows) is None
    got = filmed_end_uncoded({"period": 4, "clock": 100.0}, rows)
    assert got["filmed_uncoded"] == [3] and got["later_periods"] == []


def test_rapport_dit_l_arret_de_la_video_apres_le_codage():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert not errors
    assert 'id="finVideoNonCodee"' in html and 'id="finVideo"' not in html
    assert ("Vidéo arrêtée à P3 7:00 (dernière lecture du tableau), après la dernière période codée (P2) : début de P3 "
            "filmé mais non codé") in html
    assert "fin de P3 et P4 non filmées" in html
    assert "vidéo arrêtée à P3 7:00 : moments filmés non codés jusque-là, suite non filmée" in html
    html2, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": {"period": 4, "clock": 60.0}})
    assert "P3 et début de P4 filmés mais non codés" in html2 and "fin de P4 non filmée" in html2
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert 'id="finVideoNonCodee"' not in plain
