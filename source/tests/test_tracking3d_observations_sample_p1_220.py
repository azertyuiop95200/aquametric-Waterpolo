"""P1-220 : tendances tactiques énoncées seulement sur un échantillon suffisant ; tir à x = 0 m gardé."""
from services.tactics_link import section_html, summarize
from tracking3d.tactics import _observations


def _out(dsec=None, fsec=None):
    r = {"systemes_defensifs": [{"systeme": "pressing (homme à homme serré)", "part_pct": 100.0}],
         "formations_offensives": [{"situation": "attaque placée", "formation": "3-3", "part_pct": 100.0}],
         "transition": {}}
    if dsec is not None:
        r["systemes_defensifs_duree_s"] = dsec
    if fsec is not None:
        r["formations_offensives_duree_s"] = fsec
    return {"couverture_pct": 90, "equipes": {"Foncés": r}}


def test_short_sample_not_concluded():
    obs = _observations(_out(dsec=0.4, fsec=2.0))
    assert not any("défend surtout" in o for o in obs)
    assert not any("attaque majoritairement" in o for o in obs)
    assert any("système défensif non conclu" in o for o in obs)
    assert any("formation non conclue" in o for o in obs)


def test_sufficient_sample_concluded():
    obs = _observations(_out(dsec=120.0, fsec=90.0))
    assert any("défend surtout en pressing" in o for o in obs)
    assert any("attaque majoritairement en 3-3" in o for o in obs)


def test_old_results_without_duration_unchanged():
    obs = _observations(_out())
    assert any("défend surtout" in o for o in obs)


def test_link_section_states_sample():
    s = summarize({"observations": ["x"], "equipes": {"Foncés": _out(dsec=42.0)["equipes"]["Foncés"]}})
    html = section_html(s, job_title="t", job_url="/j", report_url=None)
    assert "sur 42 s analysées" in html


def test_shot_at_x_zero_uses_measured_point():
    from tracking3d.tactics import _action_tendencies

    seen = []

    class Pool:
        def to_goal_frame(self, xy, side):
            seen.append(tuple(xy))
            return 5.0, 0.0

    ev = [{"type": "tir", "equipe": "A", "x_m": 0.0, "y_m": 0.0, "x_depart_m": 9.0, "y_depart_m": 4.0, "t_debut_s": 1}]
    _action_tendencies(ev, {}, Pool(), lambda t: {})
    assert seen == [(0.0, 0.0)]
