"""P1-195 : section tactique sur un segment qui contient la mi-temps (les équipes changent de but).

Avant : un seul but défendu par équipe pour tout le segment (médiane des gardiennes) → toute la 2e mi-temps
analysée dans le mauvais sens (attaquantes « loin » du but : situations, formations et zones de tir faux)."""
import json

import numpy as np

from tracking3d.tactics import _halftime, analyze, Frame
from test_tracking3d_tactics import L, W, SEGMENTS, _write_match

import csv


def _mirror_after(tmp_path, t_swap):
    """2e mi-temps : tout le jeu (joueuses, gardiennes) passe de l'autre côté du bassin."""
    p = tmp_path / "trajectoires.csv"
    rows = list(csv.reader(open(p)))
    head, body = rows[0], rows[1:]
    for r in body:
        if float(r[1]) >= t_swap:
            r[5] = str(L - float(r[5]))
            r[6] = str(W - float(r[6]))
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(body)


TWO_HALVES = SEGMENTS * 2 + SEGMENTS * 2            # 2 × 110 s ; mi-temps à 110 s
T_SWAP = 110.0


def _score(r, truth):
    ok = n = 0
    for t, att, fname, _, sit in truth:
        if t < T_SWAP:
            continue
        seg = [s for s in r["chronologie"] if s["debut_s"] <= t < s["fin_s"]]
        n += 1
        if seg:
            ok += seg[0]["situation"] == sit and seg[0]["attaque"] == ("Clairs" if att == "A" else "Foncés") \
                and seg[0]["formation"] == fname
    return ok / n


def test_second_half_recovered_with_halftime_setting(tmp_path):
    truth = _write_match(tmp_path, TWO_HALVES, noise=0.5)
    _mirror_after(tmp_path, T_SWAP)
    (tmp_path / "resume.json").write_text(json.dumps({"mi_temps_s": T_SWAP}))
    r = analyze(tmp_path)
    assert r["mi_temps_s"] == T_SWAP and r["mi_temps_source"] == "réglage du suivi"
    assert r["buts_defendus_2e_mi_temps"] == {tm: 1 - s for tm, s in r["buts_defendus"].items()}
    assert _score(r, truth) >= 0.8


def test_second_half_recovered_from_goalkeepers_switch(tmp_path):
    truth = _write_match(tmp_path, TWO_HALVES, noise=0.5)
    _mirror_after(tmp_path, T_SWAP)
    r = analyze(tmp_path)
    assert r["mi_temps_source"] == "changement de côté des gardiennes"
    assert abs(r["mi_temps_s"] - T_SWAP) <= 1.0
    assert _score(r, truth) >= 0.8


def test_no_switch_invented_on_constant_sides(tmp_path):
    _write_match(tmp_path, SEGMENTS * 3, noise=0.5)
    r = analyze(tmp_path)
    assert r["mi_temps_s"] is None and r["mi_temps_source"] is None


def test_halftime_setting_outside_segment_ignored():
    frames = [Frame(t) for t in (100.0, 101.0, 102.0)]
    assert _halftime({"mi_temps_s": 50}, frames, {}, [], L) == (None, None)
    assert _halftime({"mi_temps_s": 101.5}, frames, {}, [], L) == (101.5, "réglage du suivi")
    assert _halftime({"mi_temps_s": "abc"}, frames, {}, [], L) == (None, None)


def test_report_mentions_side_change(tmp_path):
    from tracking3d.tactics import run_on_results
    _write_match(tmp_path, TWO_HALVES, noise=0.5)
    _mirror_after(tmp_path, T_SWAP)
    (tmp_path / "resume.json").write_text(json.dumps({"mi_temps_s": T_SWAP}))
    run_on_results(tmp_path)
    html = (tmp_path / "rapport_tactique.html").read_text(encoding="utf-8")
    assert "Changement de côté pris en compte à 110 s" in html
