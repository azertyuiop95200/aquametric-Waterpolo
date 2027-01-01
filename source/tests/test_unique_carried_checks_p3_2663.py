"""P3-2663 (sonde 706 `sonde_un_fichier_pause.py --pause 20 --reimport-after-parts --q3-codage --q3-oubli --tm-exclusion
--sans-colonne-equipe --xlsx classeur --feuilles q3 --tableaux mt-juste --duree 7`) : même XML importé puis réimporté
(« Ajouter »), puis feuilles et tableaux : « Match.xml : instant vidéo = DÉBUT de chaque clip … » deux fois, mot pour mot,
dans les points à vérifier de la page Statistiques. Un même avis n'est repris qu'une fois ; des avis différents restent."""
from match_stats_routes import _carry_previous_checks

CLIP = "Match.xml : instant vidéo = DÉBUT de chaque clip (durée médiane 5 s) — à vérifier"


def test_meme_avis_repris_une_seule_fois():
    prev = {"video_checks": ["import précédent (01/01/2027 21:58 UTC) : " + CLIP, CLIP, "Autre.xml : autre avis"]}
    out = _carry_previous_checks({"video_checks": []}, prev, "01/01/2027 21:59 UTC")
    assert sum(CLIP in c for c in out["video_checks"]) == 1
    assert any("Autre.xml : autre avis" in c for c in out["video_checks"])


def test_avis_du_nouvel_import_garde_en_premier():
    out = _carry_previous_checks({"video_checks": [CLIP]}, {"video_checks": [CLIP]}, "01/01/2027 21:59 UTC")
    assert out["video_checks"] == [CLIP]


def test_points_rappeles_sans_doublon(monkeypatch, tmp_path):
    import json
    import match_stats_routes as msr

    class M:
        id, owner_id, team_id = 1, 2, 3

    class C:
        revision = 4
    log = tmp_path / "log.json"
    log.write_text(json.dumps({"owner_id": 2, "team_id": 3, "revision": 4, "summary": {
        "conflicts": ["import précédent (01/01/2027 21:58 UTC) : " + CLIP, "import précédent (01/01/2027 21:58 UTC) : " + CLIP,
                      "Q2.xml : autre point"]}}), encoding="utf-8")
    monkeypatch.setattr(msr, "_import_log_path", lambda match: log)
    points, overlaps = msr._last_import_file_checks(M(), C())
    assert sum(CLIP in p for p in points) == 1 and "Q2.xml : autre point" in points and overlaps == []
