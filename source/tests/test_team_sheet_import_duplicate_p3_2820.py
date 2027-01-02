"""P3-2820 (lacune 721, sonde `sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur --doublon video-reenc-avant
--feuilles ecart --tableaux mt-ecart --xlsx classeur --duree 8:00`) : l'avis d'import du tableau d'équipes « buts de la feuille A 3 – 1 B,
buts codés A 2 – 1 B : écart pour l'équipe A » ne rappelait pas que les 2 buts codés de l'équipe A sont au même instant (doublon
probable, dit ailleurs sur la page)."""
from analytics.app_bridge import team_sheet_conflicts


def _goal(team, period, chrono):
    return {"_tir": True, "_but": True, "_equipe": team, "periode": str(period), "chrono": chrono}


def test_doublon_rappele_dans_l_avis():
    kept = [_goal("A", 1, "6:15"), _goal("A", 1, "6:15"), _goal("B", 2, "3:00")]
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 1})], kept)
    assert len(out) == 1 and "écart pour l'équipe A" in out[0], out
    assert ("; parmi les buts codés, 2 buts de l'équipe A au même instant (P1 6:15) : doublon probable (sans ce doublon, "
            "1 but codé : l'écart serait de 2) — à vérifier") in out[0], out
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 1, "B": 1})], kept)
    assert "(P1 6:15) : doublon probable, qui explique cet écart — à vérifier" in out[0], out


def test_rien_sans_doublon_ou_pour_l_equipe_sans_ecart():
    kept = [_goal("A", 1, "6:15"), _goal("A", 1, "5:15"), _goal("B", 2, "3:00"), _goal("B", 2, "3:00")]
    out = team_sheet_conflicts([("equipes.xlsx", {"A": 3, "B": 2})], kept)
    assert len(out) == 1 and "doublon" not in out[0], out
