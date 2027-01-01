"""P2-2680 (sonde 708) : un but rejeté à l'import (chrono invalide…) manque à buts_periode : « Granville marque autant dans
chaque période (1 but) » alors qu'un 2e but de Granville, rejeté, n'était pas compté. La limite est dite dans les points
clés ; rien n'est compté ni deviné (instant inconnu)."""
from analytics.cli import generate_report

TEXT = ("periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,5:20,B,9,tir,but\n2,4:50,A,7,tir,but\n")


def _keys(meta):
    html, _ = generate_report(TEXT, team_names=("Granville", "Lille"), meta=meta)
    keys = html[html.index('<section id="cles">'):]
    return keys[:keys.index('</section>')]


def test_rejected_goal_limits_best_period():
    keys = _keys({"buts_rejetes": {"A": 1}})
    assert "Granville marque autant dans chaque période (1 but)" in keys
    assert ("1 but rejeté au dernier import (Granville 1, instant inconnu) n’est pas compté dans la meilleure période et "
            "la régularité ci-dessus — à recoder pour les établir.") in keys, keys


def test_no_note_without_rejected_goal_or_ranking():
    assert "dans la meilleure période et la régularité" not in _keys(None)
    # Lille n'a qu'une période codée avec but : aucune meilleure période dite pour Lille -> pas de réserve pour Lille.
    html, _ = generate_report("periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n",
                              team_names=("Granville", "Lille"), meta={"buts_rejetes": {"B": 1}})
    assert "dans la meilleure période et la régularité" not in html
