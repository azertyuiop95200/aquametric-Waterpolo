"""P0-10 (g) : résumé du suivi vidéo joint à l'export — pistes anonymes, absences écrites, jamais de zéro inventé."""
import csv
import io
import json

from analytics.tracking_export import WARNING, export_files, team_totals, tracks_csv


def _tracking(with_b=True):
    # Piste 1 (A) : 1 m/s en ligne droite pendant 10 s ; piste 2 (B) facultative.
    t1 = [[i * 0.5, 5.0 + 0.5 * i, 10.0] for i in range(21)]
    tracks = {"1": {"team": "A", "points": t1}}
    if with_b:
        tracks["2"] = {"team": "B", "points": [[i * 0.5, 20.0, 5.0 + 0.25 * i] for i in range(21)]}
    return {"frames": [], "tracks": tracks, "quality": {"images": 21, "images_perdues": 0}, "attack": {"A": 1},
            "mi_temps_s": None}


def test_tracks_csv_measures_distance_per_anonymous_track():
    rows = list(csv.DictReader(io.StringIO(tracks_csv(_tracking()))))
    assert [r["piste"] for r in rows] == ["1", "2"]
    a = rows[0]
    assert a["equipe"] == "A" and abs(float(a["distance_m"]) - 10.0) < 0.6 and abs(float(a["vitesse_moy_m_s"]) - 1.0) < 0.1
    assert abs(float(rows[1]["distance_m"]) - 5.0) < 0.6


def test_team_without_track_is_not_measured_not_zero():
    totals = team_totals(_tracking(with_b=False))
    assert totals["B"] is None and totals["A"]["pistes"] == 1
    files = export_files(_tracking(with_b=False), ("Granville", "Adv"))
    text = files["LISEZMOI_suivi.txt"]
    assert "Adv : aucune piste exploitable (non mesuré, pas zéro)" in text
    assert WARNING in text and "inconnu" in text            # mi-temps non renseignée : dit
    assert "pas une distance par joueuse" in text


def test_export_files_keep_raw_positions():
    files = export_files(_tracking())
    assert set(files) == {"LISEZMOI_suivi.txt", "pistes.csv", "suivi_positions.json"}
    raw = json.loads(files["suivi_positions.json"])
    assert raw["tracks"]["1"]["team"] == "A" and raw["quality"]["images"] == 21
    assert files["pistes.csv"].startswith("﻿piste,equipe")


def test_track_with_only_rejected_steps_has_no_speed_not_zero():
    """P1-94 : piste dont aucun pas n'est exploitable (images espacées de plus d'1 s) : vitesses vides, jamais « 0,00 »."""
    jumps = [[i * 2.0, 2.0 + 0.5 * i, 10.0] for i in range(6)]
    tracking = {"frames": [], "tracks": {"7": {"team": "A", "points": jumps}}, "quality": {}, "mi_temps_s": None}
    row = next(csv.DictReader(io.StringIO(tracks_csv(tracking))))
    assert row["vitesse_moy_m_s"] == "" and row["vitesse_max_m_s"] == "" and row["points_rejetes"] != "0"


def test_unreliable_team_split_is_written_even_for_old_tracking():
    # Suivi calculé avant P1-96 : pas de champ « attribution_equipes », seulement la séparation brute.
    tr = _tracking()
    tr["quality"] = {"images": 21, "separation_couleurs": 1.6, "tailles_clusters": [200, 190]}
    text = export_files(tr)["LISEZMOI_suivi.txt"]
    assert "NON FIABLE" in text
    assert "NON FIABLE" not in export_files(_tracking())["LISEZMOI_suivi.txt"]   # non mesuré : rien d'inventé
