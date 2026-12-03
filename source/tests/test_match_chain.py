"""Match entier à la chaîne : identités par numéro, même sens de jeu, une chronologie, tactique et cartes."""
import csv
import json

from match_chain import build


def _quarter(d, flip):
    d.mkdir(parents=True)
    (d / "resume.json").write_text(json.dumps({"debut_s": 0.0, "duree_s": 10.0}), encoding="utf-8")
    with open(d / "joueuses.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["id", "joueuse", "equipe", "numero", "temps_presence_s", "distance_m", "vitesse_max_ms"])
        w.writerow([1, "GP1", "Jaunes", 1, 10, 5, 1.0])
        w.writerow([2, "P7", "Jaunes", 7, 10, 20, 2.0])
        w.writerow([3, "D?2", "Bleus", "", 10, 18, 1.8])
        w.writerow([4, "GD1", "Bleus", 1, 10, 4, 1.0])
    with open(d / "trajectoires.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "t_s", "id", "joueuse", "equipe", "x_m", "y_m", "z_m"])
        for k in range(100):
            t = k / 10
            gx = 24.0 if flip else 1.0                  # gardienne jaune : à droite si l'équipe a changé de côté
            w.writerow([k, t, 1, "GP1", "Jaunes", gx, 10, 0.1])
            w.writerow([k, t, 2, "P7", "Jaunes", 12 + (3 if flip else -3), 8, 0.1])
            w.writerow([k, t, 3, "D?2", "Bleus", 13, 12, 0.1])
            w.writerow([k, t, 4, "GD1", "Bleus", 25 - gx, 10, 0.1])
    (d / "ballon.csv").write_text("frame,t_s,u_px,v_px,x_m,y_m,z_m,etat,porteuse\n0,0,,,12,8,0.5,tenu,P7\n", encoding="utf-8")
    (d / "evenements.csv").write_text("type;t_debut_s;de;vers;equipe\ntir;5.0;P7;;A\n", encoding="utf-8")


def test_chain_links_identities_turns_sides_and_produces_tactics_and_maps(tmp_path):
    _quarter(tmp_path / "q1", flip=False)
    _quarter(tmp_path / "q3", flip=True)                 # après la mi-temps : côtés inversés
    out = tmp_path / "match"
    r = build([{"label": "Q1", "dir": str(tmp_path / "q1"), "duration_s": 10},
               {"label": "Q3", "dir": str(tmp_path / "q3"), "duration_s": 10}], out, "Jaunes", "Bleus")
    assert r["sens_retourne"] == {"Q1": False, "Q3": True} and r["duree_s"] == 20
    names = {j["joueuse"]: j for j in r["joueuses"]}
    assert names["P7"]["quarts"] == "Q1 Q3" and names["P7"]["distance_m"] == 40      # même joueuse sur le match
    assert "Q1·D?2" in names and "Q3·D?2" in names                                     # sans numéro : jamais fusionnée
    rows = list(csv.DictReader(open(out / "trajectoires.csv", encoding="utf-8")))
    gk = [float(x["x_m"]) for x in rows if x["joueuse"] == "GP1"]
    assert max(gk) < 12.5                               # gardienne jaune toujours à gauche après retournement
    t = [float(x["t_s"]) for x in rows if x["joueuse"] == "P7"]
    assert min(t) == 0 and max(t) >= 19.8               # une seule chronologie
    ev = list(csv.DictReader(open(out / "evenements.csv", encoding="utf-8"), delimiter=";"))
    assert [float(e["t_debut_s"]) for e in ev] == [5.0, 15.0] and ev[1]["partie"] == "Q3"
    assert (out / "cartes_equipes.png").exists() and (out / "cartes_joueuses.png").exists()
    assert (out / "tactique.json").exists()
