"""Sonde de bout en bout (agent) : deux fichiers vidéo à bandeau + deux timelines Sportscode XML, vraie analyse.

Usage (depuis source/, variables d'environnement de test neuves) :
  PYTHONPATH=. DATABASE_URL=sqlite:///$T/s.db UPLOAD_DIR=$T/up EVIDENCE_DIR=$T/ev \
      python tools/sonde_deux_fichiers.py --out $T/sonde [--duree 7:00] [--q2-start 360] [--lille-goal-unfilmed]

Scénario : Q1.mp4 (90 s, Q1 1:30 → 0:00, but Granville à 30 s) ; Q2.mp4 (90 s, Q2 <q2-start> → …, but Granville à
70 s ; option : bandeau déjà 1–1 au début de Q2 = but de Lille pendant le début de Q2 non filmé, sinon but de Lille à
40 s). Les pages Statistiques et Résultat sont écrites dans --out (HTML) avec leur texte brut (.txt).
Script non utilisé par l'application ni par les tests : outil de sonde réutilisable (passage 571).
"""
import argparse
import html
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BANNER_Y = 0  # passage 672 : --bandeau-bas → 432 (bandeau en bas de l'image)
CLOCK_X = 520  # passage 672 : --chrono-droite → 720 (chrono tout à droite)


def _clock_expr(period, start, frozen=0):
    # passage 639 : frozen > 0 : chrono arrêté à start pendant les frozen premières secondes du fichier
    el = f"max(t-{frozen}\\,0)" if frozen else "t"
    return (rf"Q{period} %{{eif\:floor(({start}-{el})/60)\:d}}\:%{{eif\:mod(floor({start}-{el})\,60)\:d\:2}}")


def make_video(path, period, start, layers, duration=90, frozen=0, banner=True):
    """layers : [(t0, t1, 'a - b')] : score affiché entre t0 et t1. banner=False (passage 671) : aucun bandeau."""
    if not banner:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"color=c=0x1e6fa8:s=854x480:r=10:d={duration}", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "30", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=300)
        return
    vf = [f"drawbox=x=0:y={BANNER_Y}:w=854:h=48:color=black@1:t=fill"]
    for t0, t1, score in layers:
        vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=20:y={BANNER_Y + 10}:text='GRANVILLE {score} LILLE'"
                  f":enable='between(t,{t0},{t1})'")
    vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x={CLOCK_X}:y={BANNER_Y + 10}:text='{_clock_expr(period, start, frozen)}'")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=0x1e6fa8:s=854x480:r=10:d={duration}", "-vf", ",".join(vf), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=300)


def _instance(start, code, labels):
    lab = "".join(f"<label><group>{g}</group><text>{t}</text></label>" for g, t in labels)
    return f"<instance><ID>1</ID><start>{start}</start><end>{start + 5}</end><code>{code}</code>{lab}</instance>"


def timeline(instances):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<file><SESSION_INFO><start_time>x</start_time></SESSION_INFO>'
            "<ALL_INSTANCES>" + "".join(instances) + "</ALL_INSTANCES><ROWS></ROWS></file>").encode()


def goal(start, period, clock, team, player):
    return _instance(start, "Shot", [("Period", f"Q{period}"), ("Clock", clock), ("Team", team), ("Player", player),
                                     ("Result", "Goal")])


def _xlsx_bytes(sheets):
    """passage 673 : [(nom_feuille, texte CSV « ; »)] → octets d'un classeur .xlsx (openpyxl)."""
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, txt in sheets:
        ws = wb.create_sheet(name)
        for line in txt.strip().splitlines():
            ws.append([int(c) if c.isdigit() else c for c in line.split(";")])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sheet_files(args, named):
    """named : [(nom_fichier_csv, nom_periode, texte)] → liste de fichiers à envoyer selon --xlsx."""
    xl = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    # passage 685 : un tableau d'équipes a déjà une colonne par équipe — pas d'onglet par équipe (classeur simple)
    if args.xlsx == "classeur" or (args.xlsx == "classeur-equipes" and named[0][0].startswith("equipes")):
        return [("files", ("equipes.xlsx" if named[0][0].startswith("equipes") else "stats.xlsx", _xlsx_bytes([(p, t) for _, p, t in named]), xl))]
    if args.xlsx == "classeur-equipes":  # passage 675 : un onglet par équipe ET par période (« Granville Q1 », « Lille Q1 »…)
        tabs = []
        for _, p, t in named:
            head, *rows = t.strip().splitlines()
            for team in dict.fromkeys(r.split(";")[0] for r in rows):
                mine = [r for r in rows if r.split(";")[0] == team]
                if args.sans_colonne_equipe:
                    head2, mine = ";".join(head.split(";")[1:]), [";".join(r.split(";")[1:]) for r in mine]
                else:
                    head2 = head
                tabs.append((f"{team} {p}", "\n".join([head2] + mine)))
        return [("files", ("stats.xlsx", _xlsx_bytes(tabs), xl))]
    if args.xlsx == "fichiers":
        return [("files", (f.rsplit(".", 1)[0] + ".xlsx", _xlsx_bytes([(p, t)]), xl)) for f, p, t in named]
    return [("files", (f, t.encode(), "text/csv")) for f, _, t in named]


def _autres(txt):
    """--entetes-autres : « Equipe;Bonnet;Buts;Tirs » → « Club;N°;Nom;G;T »."""
    lines = txt.strip().splitlines()
    out = ["Club;N°;Nom;G;T"]
    for ln in lines[1:]:
        e, b, g, t = ln.split(";")
        out.append(f"{e};{b};Joueuse {b};{g};{t}")
    return "\n".join(out) + "\n"


def text_of(page):
    page = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--duree", default="")
    ap.add_argument("--q2-start", type=int, default=360)
    ap.add_argument("--lille-goal-unfilmed", action="store_true")
    ap.add_argument("--code-lille", default="", help="chrono codé du but de Lille (ex. 6:30), vide = non codé")
    ap.add_argument("--lille-video-s", type=float, default=1.0)
    ap.add_argument("--doublon", choices=["", "video", "video-reenc", "xml", "xml2", "both", "video-reenc-apres", "video-reenc-avant"], default="",
                    help="importer Q1 une deuxième fois (« Q1 copie.mp4 » / « Q1 copie.xml ») : 3 fichiers dont un en double")
    ap.add_argument("--reimport", default="", help="après création : réimporter Q2.xml sous ce nom (mode ajouter)")
    ap.add_argument("--chevauchement", action="store_true",
                    help="Partie1.mp4 (Q1 3:00 → 1:30) + Partie2.mp4 (Q1 1:50 → 0:20) : 20 s en commun, but de Granville "
                         "à Q1 1:45 dans le recouvrement, codé dans les deux XML ; but de Lille à Q1 1:00 (partie 2)")
    ap.add_argument("--chevauchement-variante", choices=["", "chrono", "joueur", "seul2"], default="",
                    help="avec --chevauchement : but du recouvrement codé dans Partie2.xml à 1:44 (chrono), "
                         "avec un autre joueur (joueur), ou seulement dans Partie2.xml (seul2)")
    ap.add_argument("--feuilles", choices=["", "juste", "ecart", "q12", "mt-juste", "mt-ecart"], default="",
                    help="après création : importer des feuilles par joueuse Q1.csv … Q4.csv (mode ajouter) ; juste = "
                         "cohérentes avec le codage, ecart = Granville #4 avec 2 buts en Q1, q12 = seulement Q1.csv et Q2.csv")
    ap.add_argument("--tableaux", choices=["", "juste", "ecart", "mt-ecart"], default="",
                    help="après création : tableaux de totaux par équipe equipes_q1.csv … equipes_q4.csv, périodes déclarées "
                         "(mode ajouter) ; ecart = Granville 2 buts en P1 (le tableau de score lit 1–0 à la fin de P1)")
    ap.add_argument("--sup-trou", action="store_true",
                    help="exclusion de Lille #9 à Q1 0:10 (filmée, fin de Q1) puis but de Granville #4 à Q2 7:55, pendant le "
                         "début de Q2 non filmé (Q2.mp4 commence à <q2-start>, bandeau déjà 2–0)")
    ap.add_argument("--sans-chrono", action="store_true",
                    help="passage 595 : timelines sans étiquette Clock (instants vidéo de chaque fichier seulement)")
    ap.add_argument("--dater", action="store_true",
                    help="passage 595 : après création, cliquer « Dater les actions du journal au tableau »")
    ap.add_argument("--dater-fin", action="store_true",
                    help="passage 595 : « Dater les actions du journal au tableau » APRÈS les autres imports (feuilles, tableaux)")
    ap.add_argument("--q2-fige", type=int, default=0,
                    help="passage 639 : Q2.mp4 s'ouvre sur un chrono arrêté (Q2 <q2-start> affiché N s, puis décompte)")
    ap.add_argument("--sans-xml", action="store_true",
                    help="passage 649 : importer seulement les deux vidéos (aucune timeline : pas de codage)")
    ap.add_argument("--trois", action="store_true",
                    help="passage 696 : 3e fichier Q3.mp4 (60 s, Q3 7:00 →, bandeau 3–1 dès le début = but de Granville "
                         "entre Q2.mp4 et Q3.mp4, puis 3–2 à 30 s, but de Lille codé dans Q3.xml)")
    ap.add_argument("--bandeau-bas", action="store_true", help="passage 672 : bandeau en bas de l'image")
    ap.add_argument("--chrono-droite", action="store_true", help="passage 672 : chrono tout à droite (x=720)")
    ap.add_argument("--q1-sans-bandeau", action="store_true",
                    help="passage 671 : le 1er fichier vidéo n'a aucun bandeau (filmé des tribunes), le 2e en a un")
    ap.add_argument("--sans-colonne-equipe", action="store_true",
                    help="passage 675 : avec --xlsx classeur-equipes, onglets sans colonne Equipe (équipe lue dans le nom de l'onglet)")
    ap.add_argument("--xlsx", choices=["", "classeur", "fichiers", "classeur-equipes"], default="",
                    help="passage 673 : feuilles / tableaux en Excel — classeur = UN .xlsx avec une feuille par période "
                         "(noms Q1…Q4 / MT1, MT2), fichiers = un .xlsx par période")
    ap.add_argument("--entetes-autres", action="store_true",
                    help="passage 673 : feuilles par joueuse d'une autre source (colonnes « Club;N°;Nom;G;T »)")
    args = ap.parse_args()
    global BANNER_Y, CLOCK_X
    BANNER_Y = 432 if args.bandeau_bas else 0
    CLOCK_X = 720 if args.chrono_droite else 520
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    q1, q2 = out / "Q1.mp4", out / "Q2.mp4"
    make_video(q1, 1, 90, [(0, 30, "0 - 0"), (30, 90, "1 - 0")])
    s = args.q2_start
    fz = args.q2_fige
    if args.lille_goal_unfilmed:
        make_video(q2, 2, s, [(0, 70, "1 - 1"), (70, 90, "2 - 1")], frozen=fz)
    else:
        make_video(q2, 2, s, [(0, 40, "1 - 0"), (40, 70, "1 - 1"), (70, 90, "2 - 1")], frozen=fz)
    mmss = lambda v: f"{v // 60}:{v % 60:02d}"  # noqa: E731
    x1 = timeline([goal(30, 1, mmss(60), "Granville", "4")])
    inst2 = [goal(70, 2, mmss(s - 70 + fz), "Granville", "7")]
    if not args.lille_goal_unfilmed:
        inst2.append(goal(40, 2, mmss(s - 40 + fz), "Lille", "9"))
    elif args.code_lille:
        inst2.append(goal(args.lille_video_s, 2, args.code_lille, "Lille", "9"))
    x2 = timeline(inst2)
    names = ("Q1.mp4", "Q2.mp4", "Q1.xml", "Q2.xml")
    if args.sup_trou:
        make_video(q2, 2, s, [(0, 40, "2 - 0"), (40, 70, "2 - 1"), (70, 90, "3 - 1")])
        excl = _instance(80, "Exclusion", [("Period", "Q1"), ("Clock", "0:10"), ("Team", "Lille"), ("Player", "9")])
        x1 = timeline([goal(30, 1, mmss(60), "Granville", "4"), excl])
        x2 = timeline(inst2 + [goal(args.lille_video_s, 2, "7:55", "Granville", "4")])
    if args.chevauchement:
        make_video(q1, 1, 180, [(0, 75, "0 - 0"), (75, 90, "1 - 0")])
        make_video(q2, 1, 110, [(0, 5, "0 - 0"), (5, 50, "1 - 0"), (50, 90, "1 - 1")])
        x1 = timeline([goal(75, 1, "1:45", "Granville", "4")])
        var = args.chevauchement_variante
        twin = goal(5, 1, "1:44" if var == "chrono" else "1:45", "Granville", "7" if var == "joueur" else "4")
        x2 = timeline([twin, goal(50, 1, "1:00", "Lille", "9")])
        if var == "seul2":
            x1 = timeline([])
        names = ("Partie1.mp4", "Partie2.mp4", "Partie1.xml", "Partie2.xml")
    if args.q1_sans_bandeau:
        make_video(q1, 1, 90, [], banner=False)

    if args.sans_chrono:
        x1, x2 = (re.sub(rb"<label><group>Clock</group><text>[^<]*</text></label>", b"", x) for x in (x1, x2))
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    email = f"sonde-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/register", data={"name": "Sonde", "email": email, "password": "password123"}, follow_redirects=False)
    data = {"team_name": "Granville", "opponent": "Lille", "video_url": ""}
    if args.duree:
        data["duree_periode"] = args.duree
    files = [("video_file", (names[0], q1.read_bytes(), "video/mp4")),
             ("video_file", (names[1], q2.read_bytes(), "video/mp4")),
             ("files", (names[2], x1, "application/xml")), ("files", (names[3], x2, "application/xml"))]
    if args.trois:  # passage 696 : vidéo assemblée de 3 fichiers importés
        q3 = out / "Q3.mp4"
        make_video(q3, 3, 420, [(0, 30, "3 - 1"), (30, 60, "3 - 2")], duration=60)
        files.insert(2, ("video_file", ("Q3.mp4", q3.read_bytes(), "video/mp4")))
        files.append(("files", ("Q3.xml", timeline([goal(30, 3, "6:30", "Lille", "9")]), "application/xml")))
    if args.sans_xml:
        files = [f for f in files if f[0] == "video_file"]
    if args.doublon in ("video-reenc", "video-reenc-apres", "video-reenc-avant"):  # même partie réencodée : contenu différent octet pour octet
        # passage 661 : « video-reenc-apres » nomme la copie « Reprise Q1.mp4 » (triée APRÈS Q2.mp4 : copie d'une
        # partie séparée de l'original par un fichier d'une autre période)
        # « video-reenc-avant » : « 0 Q1 copie.mp4 », triée AVANT Q1.mp4 (la copie devient la partie 1)
        nom_copie = {"video-reenc-apres": "Reprise Q1.mp4", "video-reenc-avant": "0 Q1 copie.mp4"}.get(args.doublon,
                                                                                                    "Q1 copie.mp4")
        q1b = out / nom_copie
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(q1), "-c:v", "libx264", "-crf", "34",
                        "-pix_fmt", "yuv420p", str(q1b)], check=True, timeout=300)
        files.insert(2, ("video_file", (nom_copie, q1b.read_bytes(), "video/mp4")))
    if args.doublon in ("video", "both"):
        files.insert(2, ("video_file", ("Q1 copie.mp4", q1.read_bytes(), "video/mp4")))
    if args.doublon in ("xml", "both"):
        files.append(("files", ("Q1 copie.xml", x1, "application/xml")))
    if args.doublon == "xml2":
        files.append(("files", ("Q2 copie.xml", x2, "application/xml")))
    t0 = time.time()
    r = client.post("/matches", data=data, files=files, follow_redirects=False)
    print("POST /matches", r.status_code, r.headers.get("location"), f"{time.time() - t0:.1f}s")
    if r.status_code >= 400 or "location" not in r.headers:
        (out / "post.html").write_text(r.text)
        (out / "post.txt").write_text(text_of(r.text))
        print(text_of(r.text)[:1500])
        return 1
    mid = int(re.search(r"/matches/(\d+)", r.headers.get("location", "")).group(1))
    if args.dater:
        r = client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=True)
        print("dater", r.status_code, r.url)
        (out / "dater.txt").write_text(text_of(r.text))
    if args.reimport:
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=[("files", (args.reimport, x2, "application/xml"))])
        print("réimport", r.status_code, r.url)
        (out / "reimport.html").write_text(r.text)
        (out / "reimport.txt").write_text(text_of(r.text))
    if args.feuilles.startswith("mt-"):  # passage 623 : feuilles par joueuse de MI-TEMPS MT1.csv / MT2.csv (MT2 sans but ;
        # mt-ecart : Granville 3 buts en MT1, 2 filmés)
        g4 = 2 if args.feuilles == "mt-ecart" else 1
        sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 1}\nGranville;7;1;2\nLille;9;1;1\n",
                  2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n"}
        if args.entetes_autres:
            sheets = {k: _autres(v) for k, v in sheets.items()}
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [(f"MT{h}.csv", f"MT{h}", sheets[h]) for h in (1, 2)]))
        print("feuilles", r.status_code, r.url)
        (out / "feuilles.html").write_text(r.text)
        (out / "feuilles.txt").write_text(text_of(r.text))
    elif args.feuilles:
        g4 = 2 if args.feuilles == "ecart" else 1
        sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 1}\nGranville;7;0;0\nLille;9;0;1\n",
                  2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nGranville;7;1;2\nLille;9;1;1\n",
                  3: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n",
                  4: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n"}
        keep = (1, 2) if args.feuilles == "q12" else (1, 2, 3, 4)
        if args.entetes_autres:
            sheets = {k: _autres(v) for k, v in sheets.items()}
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [(f"Q{q}.csv", f"Q{q}", sheets[q]) for q in keep]))
        print("feuilles", r.status_code, r.url)
        (out / "feuilles.html").write_text(r.text)
        (out / "feuilles.txt").write_text(text_of(r.text))
    if args.tableaux == "mt-ecart":  # passage 592 : un tableau d'équipes par MI-TEMPS (Granville 3 buts en MT1, 2 codés)
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [("equipes_mt.csv", "Equipes", "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\n"
                                                   "Buts;3;0;1;0\n")]))
        print("tableaux", r.status_code, r.url)
        (out / "tableaux.html").write_text(r.text)
        (out / "tableaux.txt").write_text(text_of(r.text))
    elif args.tableaux:
        goals = {1: ("2" if args.tableaux == "ecart" else "1", "0"), 2: ("1", "1"), 3: ("0", "0"), 4: ("0", "0")}
        ext = "xlsx" if args.xlsx == "fichiers" else "csv"
        decl = [] if args.xlsx in ("classeur", "classeur-equipes") else [f"equipes_q{q}.{ext}={q}" for q in goals]
        r = client.post(f"/matches/{mid}/codage/import",
                        data={"mode": "ajouter", "periodes_fichiers": decl},
                        files=_sheet_files(args, [(f"equipes_q{q}.csv", f"Q{q}", f"Statistique;Granville;Lille\nButs;{g[0]};{g[1]}\n")
                                                  for q, g in goals.items()]))
        print("tableaux", r.status_code, r.url)
        (out / "tableaux.html").write_text(r.text)
        (out / "tableaux.txt").write_text(text_of(r.text))
    if args.dater_fin:
        r = client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=True)
        print("dater (fin)", r.status_code, r.url)
        (out / "dater.txt").write_text(text_of(r.text))
    for name, url in (("import", r.headers.get("location") or str(r.url)), ("statistiques", f"/matches/{mid}/statistiques"), ("resultat", f"/matches/{mid}/analysis/result"),
                      ("report", f"/matches/{mid}/analysis/report.html")):
        page = client.get(url)
        (out / f"{name}.html").write_text(page.text)
        (out / f"{name}.txt").write_text(text_of(page.text))
        print(name, page.status_code, len(page.text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
