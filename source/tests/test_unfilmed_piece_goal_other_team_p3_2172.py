"""P3-2172 (sonde 657 : `sonde_deux_fichiers.py --duree 7:00 --sup-trou --lille-goal-unfilmed --code-lille 6:40 --feuilles
juste --tableaux mt-ecart`) : le tableau passe de 1–0 à 2–0 pendant un morceau absent de la vidéo (but de Granville, noms lus
sur le bandeau), et le seul but codé dans ce morceau est de Lille. Le déroulé comptait ce but codé comme celui du morceau :
« égalité 1:36 » alors que le tableau lu ensuite (filmé) montre Granville devant 2–0."""
from analytics import events as ev
from analytics.cli import filmed_gaps, generate_report

GAP = {"period": 2, "clock_before": 300.0, "clock_after": 200.0, "second_before": 400.0, "second_after": 402.0,
       "missing_play_s": 98.0, "video_elapsed_s": 2.0, "score_before": [1, 0], "score_after": [2, 0]}
CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,6:00,A,4,tir,but\n2,4:00,B,7,tir,but\n3,5:00,A,4,tir,but\n4,1:00,B,9,tir,arret\n")


def test_goal_of_other_team_in_piece_cuts_the_flow():
    rows, _ = ev.load_events(CSV)
    gaps = filmed_gaps([GAP], rows, ev.PERIOD_S, a_side="left")
    assert gaps[0]["buts_equipes"] == {"A": 1, "B": 0}
    S = ev.compute(rows)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=gaps)
    assert d["coupure_non_filmee"]["debut"] == 660 and d["coupure_non_filmee"]["autre_equipe"] == ["A"]
    assert d["temps"]["total"] == 660 and not d["trous_non_filmes"]
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"),
                                   meta={"trous_video": [GAP], "cote_equipe_a": "left"})
    assert not errors
    assert ("mesuré jusqu'à P2 5:00 : 1 but marqué pendant un morceau absent de la vidéo (P2 5:00 → 3:20), d'après le "
            "tableau, par Granville ; 1 but codé dans ce morceau pour l'autre équipe (équipe du but codé à vérifier), "
            "score codé faux ensuite") in html
    assert "score codé, à vérifier" in html  # buts suivants de la liste


def test_same_team_or_unknown_side_unchanged():
    rows, _ = ev.load_events(CSV)
    S = ev.compute(rows)
    # côté du bandeau inconnu : le but codé dans le morceau le comble (comportement P2-1474)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([GAP], rows, ev.PERIOD_S))
    assert d["coupure_non_filmee"] is None and d["trous_non_filmes"]
    # côté prouvé, but de Lille au tableau (droite) et codé pour Lille : trou, pas de coupure
    gap = dict(GAP, score_after=[1, 1])
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([gap], rows, ev.PERIOD_S, a_side="left"))
    assert d["coupure_non_filmee"] is None and d["trous_non_filmes"]
    # bandeau inversé (Granville à droite) : le but de droite est celui de Granville
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([gap], rows, ev.PERIOD_S, a_side="right"))
    assert d["coupure_non_filmee"]["autre_equipe"] == ["A"]
