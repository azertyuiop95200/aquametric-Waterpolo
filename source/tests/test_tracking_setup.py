"""Calibration du suivi vidéo dans le site et intégration du suivi au rapport statistique (P0-10)."""
import json

import pytest

cv2 = pytest.importorskip("cv2")

from analytics import spatial
from analytics.cli import generate_report
from analytics.pipeline import run
from analytics.pool import Pool
from services.tracking_setup import compact, halftime_from_coding, landmarks, validate_calibration
from tests import synthetic_pool_video as sv

POOL = Pool.for_category("femmes")


def _payload(points, **extra):
    return dict({"image_cle_s": 0, "points": points, "attaque_A": "droite", "pas_s": 0.5}, **extra)


def test_landmarks_cover_both_edges_and_regulation_lines():
    lms = landmarks(POOL)
    assert len(lms) == 18 and {l["y"] for l in lms} == {0.0, 20.0}
    assert {l["x"] for l in lms} == {0.0, 2.0, 5.0, 6.0, 12.5, 19.0, 20.0, 23.0, 25.0}


def test_valid_calibration_measures_error_with_a_fifth_landmark():
    pts = sv.calibration()["points"]
    cal = validate_calibration(_payload(pts), POOL, (1280, 720), 600)
    assert cal["erreur_m"] == pytest.approx(0, abs=1e-6) and not cal["erreur_mesurable"]
    import numpy as np
    u, v = cv2.perspectiveTransform(np.float32([[[12.5, 0.0]]]), sv.homography_pool_to_image())[0, 0]
    cal = validate_calibration(_payload(pts + [[float(u), float(v), 12.5, 0.0]], mi_temps_s=300), POOL, (1280, 720), 600)
    assert cal["erreur_mesurable"] and cal["erreur_m"] < 0.05
    assert cal["attaque"] == {"A": "droite", "B": "gauche"} and cal["mi_temps_s"] == 300 and cal["categorie"] == "femmes"


@pytest.mark.parametrize("points, reason", [
    (sv.calibration()["points"][:3], "au moins 4"),
    (sv.calibration()["points"][:3] + [[500, 500, 0.0, 0.0]], "deux fois"),
    (sv.calibration()["points"][:3] + [[1500, 500, 12.5, 0.0]], "hors de l'image"),
    (sv.calibration()["points"][:3] + [[500, 500, 40.0, 0.0]], "hors du bassin"),
    (sv.calibration()["points"] + [[200, 300, 12.5, 0.0]], "incohérents"),   # 5e repère mal cliqué
])
def test_invalid_calibrations_are_refused_with_reason(points, reason):
    with pytest.raises(ValueError, match=reason):
        validate_calibration(_payload(points), POOL, (1280, 720), 600)


def test_halftime_from_coded_video_instants():
    head = "periode,chrono,equipe,joueur,type,issue,video_s\n"
    assert halftime_from_coding(head + "1,7:00,A,4,tir,but,100\n2,1:00,A,4,tir,but,900\n3,7:00,B,4,tir,but,1300\n") == 1100
    assert halftime_from_coding(head + "1,7:00,A,4,tir,but,100\n") is None
    assert halftime_from_coding("") is None


def test_orient_frames_mirrors_second_half_only():
    frames = [{"t": 10, "players": [{"team": "A", "x": 3.0, "y": 4.0}]}, {"t": 50, "players": [{"team": "A", "x": 3.0, "y": 4.0}]}]
    out = spatial.orient_frames(frames, POOL, 30)
    assert out[0]["players"][0]["x"] == 3.0 and (out[1]["players"][0]["x"], out[1]["players"][0]["y"]) == (22.0, 16.0)
    assert spatial.orient_frames(frames, POOL, None) is frames


def test_report_includes_tracking_sections_from_stored_result(tmp_path):
    video = tmp_path / "bassin.avi"
    sv.render(video, duration_s=12.0, fps=10)
    result = run(str(video), sv.calibration(), step_s=0.5)
    stored = json.loads(json.dumps(compact(result)))          # aller-retour fichier JSON (clés de pistes en texte)
    stored["mi_temps_s"] = None
    csv = ("periode,chrono,equipe,joueur,type,issue,situation,x,y,video_s\n"
           "1,7:58,A,4,tir,but,jeu_place,16,9.4,2.0\n1,7:55,B,6,tir,arret,jeu_place,4,9,4.0\n")
    html, errors = generate_report(csv, team_names=("Nice", "Lille"), tracking=stored)
    assert not errors
    assert 'id="spatial"' in html and "distance suivie" in html and "Pistes anonymes" in html
    import re
    coverage = " ".join(re.sub("<[^>]+>", " ", html.split('id="couverture"', 1)[1][:4000]).split())
    assert "Distances, vitesses, charge ● Mesuré" in coverage and "Suivi vidéo" in html
    # Tir de A codé à 16 m du but droit, cohérent avec une joueuse suivie : vue 3D du tir produite.
    assert 'id="tir3d"' in html


# --- P0-10 (f) : vidéo importée en plusieurs fichiers → une calibration et un suivi par partie -------------------

def test_part_segments_follow_manifest_and_requested_range():
    from services.tracking_setup import part_segments
    parts = [{"index": 1, "offset": 0, "duration": 600}, {"index": 2, "offset": 600, "duration": 600},
             {"index": 3, "offset": 1200, "duration": 3}]
    assert part_segments(parts) == [{"partie": 1, "debut_s": 0.0, "fin_s": 600.0},
                                    {"partie": 2, "debut_s": 600.0, "fin_s": 1200.0}]   # partie de 3 s omise
    assert part_segments(parts, 300, 900) == [{"partie": 1, "debut_s": 300.0, "fin_s": 600.0},
                                              {"partie": 2, "debut_s": 600.0, "fin_s": 900.0}]
    assert part_segments(parts[:1]) == [] and part_segments(None) == []                 # vidéo unique
    assert part_segments([{"offset": "x"}, {"offset": 1}]) == []                          # manifeste illisible


def test_merge_segment_results_never_links_tracks_across_parts_and_lists_failures():
    import pytest
    from services.tracking_setup import PART_TRACK_ID_STRIDE, merge_segment_results

    def res(t0, n):
        frames = [{"t": t0 + i, "players": [{"team": "A", "x": 5.0, "y": 5.0}]} for i in range(n)]
        return {"pool": "P", "frames": frames, "tracks": {1: {"team": "A", "points": [(t0, 5.0, 5.0)]}},
                "attack": {"A": "droite"},
                "quality": {"images": n, "images_perdues": 1, "objets_fixes_retires": 0, "erreur_calibration_m": 0.3,
                            "separation_couleurs": 4.0, "tailles_clusters": [3, 2], "moy_joueuses_par_image": 1.0}}
    s1, s2 = {"partie": 1, "debut_s": 0.0, "fin_s": 10.0}, {"partie": 2, "debut_s": 10.0, "fin_s": 20.0}
    fail = {"partie": 3, "debut_s": 20.0, "fin_s": 30.0, "raison": "lignes du bassin introuvables"}
    merged = merge_segment_results([(s2, res(10, 4)), (s1, res(0, 6))], [fail])
    assert [f["t"] for f in merged["frames"]] == sorted(f["t"] for f in merged["frames"])
    assert set(merged["tracks"]) == {PART_TRACK_ID_STRIDE + 1, 2 * PART_TRACK_ID_STRIDE + 1}
    q = merged["quality"]
    assert q["images"] == 10 and q["images_perdues"] == 2 and q["tailles_clusters"] == [6, 4]
    assert q["parties_non_mesurees"] == 1 and abs(q["moy_joueuses_par_image"] - 1.0) < 1e-9
    assert "Partie 3 : non mesurée" in q["calibration_par_partie"] and "introuvables" in q["calibration_par_partie"]
    assert q["calibration_par_partie"].index("Partie 1") < q["calibration_par_partie"].index("Partie 2")
    with pytest.raises(ValueError):
        merge_segment_results([], [fail])


def test_unreadable_calibration_image_is_a_value_error(tmp_path):
    """P1-107 : image clé au-delà de la vidéo = ValueError explicite (partie « non mesurée »), pas une erreur OpenCV."""
    video = tmp_path / "bassin.avi"
    sv.render(video, duration_s=2.0, fps=10)
    cal = sv.calibration()
    cal["image_cle_s"] = 60.0
    with pytest.raises(ValueError, match="Image de calibration illisible"):
        run(str(video), cal, step_s=0.5)
