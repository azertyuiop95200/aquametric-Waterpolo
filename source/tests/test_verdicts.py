from tracking3d.verdicts import apply


def ev(**k):
    base = {"type": "passe", "equipe": "A", "frame_debut": "100", "t_debut_s": "10", "de": "B5", "vers": "B7", "issue": ""}
    base.update(k)
    return base


def test_fausse_action_retiree():
    out, n = apply([ev()], [{"frame_debut": 101, "type_propose": "passe", "type_reel": "rien"}])
    assert out == [] and n == 1


def test_issue_et_gardienne_du_tir():
    e = ev(type="tir", issue="hors cadre", arret_par="")
    other = ev(type="tir", issue="arrêt", arret_par="GN1", frame_debut="900")
    out, n = apply([e, other], [{"frame_debut": 100, "type_propose": "tir", "type_reel": "tir",
                                 "issue_reelle": "arrêt", "joueuse_reelle": "13"}])
    assert n == 1 and out[0]["issue"] == "arrêt" and out[0]["arret_par"] == "GN13"


def test_equipe_et_type_corriges():
    out, _ = apply([ev()], [{"frame_debut": 100, "type_propose": "passe", "type_reel": "perte/interception",
                             "equipe_reelle": "B"}])
    assert out[0]["type"] == "perte/interception" and out[0]["equipe"] == "B" and out[0]["de"] == ""


def test_derniere_reponse_et_autre_type_ignore():
    v = [{"frame_debut": 100, "type_propose": "passe", "type_reel": "rien"},
         {"frame_debut": 100, "type_propose": "passe", "type_reel": "passe"},
         {"frame_debut": 100, "type_propose": "tir", "type_reel": "rien"}]
    out, n = apply([ev()], v)
    assert len(out) == 1 and n == 1 and out[0]["verifie"] == "1"


def test_but_deja_sur_la_feuille():
    sheet = ev(type="tir", issue="but", source="feuille de match", frame_debut="", t_debut_s="12")
    out, _ = apply([sheet, ev(type="tir", issue="arrêt")],
                   [{"frame_debut": 100, "type_propose": "tir", "type_reel": "tir", "issue_reelle": "but"}])
    assert out == [sheet]


def test_contre_attaque():
    out, _ = apply([ev(type="tir", issue="but")], [{"frame_debut": 100, "type_propose": "tir", "type_reel": "contre-attaque"}])
    assert out[0]["enchainement"] == "contre-attaque" and out[0]["type"] == "tir"
