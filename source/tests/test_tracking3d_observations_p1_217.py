"""P1-217 : section tactique — « l'avant-centre est doublée » seulement si ces défenses pèsent vraiment (≥ 30 %)."""
from tracking3d.tactics import _observations


def _out(systems):
    return {"couverture_pct": 90, "equipes": {"Foncés": {
        "systemes_defensifs": [{"systeme": s, "part_pct": p} for s, p in systems],
        "formations_offensives": [], "transition": {}}}}


def test_minor_doubling_system_not_reported_as_often():
    obs = _observations(_out([("pressing (homme à homme serré)", 97.0),
                              ("zone Brescia (deux défenseuses de part et d'autre de la pointe)", 3.0)]))
    assert not any("avant-centre" in o for o in obs)
    assert any("défend surtout en pressing" in o for o in obs)


def test_doubling_share_summed_and_stated():
    obs = _observations(_out([("pressing (homme à homme serré)", 60.0),
                              ("zone compacte (repli autour de la pointe)", 25.0),
                              ("zone M / lâcher sur la pointe", 15.0)]))
    line = next(o for o in obs if "avant-centre" in o)
    assert "40 %" in line


def test_share_is_described_as_time_including_man_up():
    # P3-52 : parts calculées sur les images (temps), supériorités comprises — pas un nombre d'attaques.
    obs = _observations(_out([("pressing (homme à homme serré)", 80.0)]))
    line = next(o for o in obs if "défend surtout" in o)
    assert "du temps d'attaque placée adverse analysé, supériorités comprises" in line
