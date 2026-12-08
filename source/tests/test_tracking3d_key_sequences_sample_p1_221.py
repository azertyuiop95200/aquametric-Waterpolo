"""P1-221 : séquences 3D — « dominant » nuancé sur un échantillon court ; part exprimée en temps."""
from tracking3d.tactics_viz import pick_key_sequences


def _result(dsec, fsec):
    seg = {"debut_s": 10.0, "fin_s": 14.0, "attaque": "B", "situation": "attaque placée",
           "formation": None, "defense_adverse": "zone"}
    seg2 = {"debut_s": 20.0, "fin_s": 24.0, "attaque": "A", "situation": "attaque placée",
            "formation": "3-3", "defense_adverse": None}
    a = {"systemes_defensifs": [{"systeme": "zone", "part_pct": 100.0}], "systemes_defensifs_duree_s": dsec,
         "formations_offensives": [{"situation": "attaque placée", "formation": "3-3", "part_pct": 100.0}],
         "formations_offensives_duree_s": fsec}
    return {"chronologie": [seg, seg2], "equipes": {"A": a, "B": {}}}


def test_short_sample_flagged():
    whys = " ".join(p[2] for p in pick_key_sequences(_result(3.0, 4.0)))
    assert whys.count("tendance non conclue") == 2
    assert "du temps d'attaque placée analysé" in whys
    assert "des attaques placées" not in whys


def test_long_sample_not_flagged():
    whys = " ".join(p[2] for p in pick_key_sequences(_result(120.0, 90.0)))
    assert "non conclue" not in whys
