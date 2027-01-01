"""Sonde de bout en bout (agent, passage 574) : UN fichier vidéo couvrant Q1 + pause filmée + Q2, timeline Sportscode XML.

Usage (depuis source/, variables d'environnement de test neuves) :
  PYTHONPATH=. DATABASE_URL=sqlite:///$T/s.db UPLOAD_DIR=$T/up EVIDENCE_DIR=$T/ev \
      python tools/sonde_un_fichier_pause.py --out $T/sonde [--pause 30] [--pause-board frozen|blank] [--reimport-after-parts]

Scénario : 0–90 s Q1 1:30 → 0:00 (but Granville à 30 s) ; pause de --pause s (bandeau figé « Q1 0:00 » ou retiré) ;
puis Q2 8:00 → 6:30 (but Lille 40 s après la reprise, but Granville 70 s après). Timeline XML : instants du fichier unique.
--reimport-after-parts : on ajoute ensuite une 2ᵉ partie vidéo (Q3, 60 s) puis on réimporte le même XML en mode « Ajouter ».
Pages Statistiques, Résultat et report.html écrites dans --out (HTML + texte brut). Outil non utilisé par l'application.
"""
import argparse
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sonde_deux_fichiers import FONT, _sheet_files, goal, text_of, timeline  # noqa: E402


def make_single(path, pause, board, q1_len=90, tm=0, lille=40, no_board=False, tm_text=False):
    q1_end, q2_start = q1_len, q1_len + pause
    end = q2_start + 90 + tm
    tm0 = q2_start + 20  # passage 594 : temps mort à Q2 7:40, bandeau vidé tm s, chrono arrêté
    vf = ["drawbox=x=0:y=0:w=854:h=48:color=black@1:t=fill"]
    layers = [(0, 30, "0 - 0"), (30, q2_start + lille + tm, "1 - 0"), (q2_start + lille + tm, q2_start + 70 + tm, "1 - 1"),
              (q2_start + 70 + tm, end, "2 - 1")]
    tm_off = f"*not(between(t,{tm0},{tm0 + tm}))" if tm else ""
    for t0, t1, score in layers:
        en = f"between(t,{t0},{t1})" + tm_off
        if board == "blank":
            en += f"*not(between(t,{q1_end + 0.5},{q2_start - 0.5}))"
        vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=20:y=10:text='GRANVILLE {score} LILLE'"
                  f":enable='{en}'")
    if tm and tm_text:  # passage 595 : bandeau « TEMPS MORT LILLE 00:58 » à la place du score pendant le temps mort
        vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=20:y=10:text='TEMPS MORT LILLE'"
                  f":enable='between(t,{tm0},{tm0 + tm})'")
        vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=520:y=10:"
                  rf"text='%{{eif\:floor(({tm0 + tm}-t))\:d}}'"
                  f":enable='between(t,{tm0},{tm0 + tm})'")
    # passage 637 : chrono de Q1 figé à la coupure (q1_len < 90 : la pause montrait encore Q1 jusqu'à 0:00)
    q1t = f"max(90-min(t\\,{q1_end})\\,0)"
    q1c = rf"Q1 %{{eif\:floor({q1t}/60)\:d}}\:%{{eif\:mod(floor({q1t})\,60)\:d\:2}}"
    vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=520:y=10:text='{q1c}'"
              f":enable='lt(t,{q1_end + 0.5 if board == 'blank' else q2_start})'")
    s = q2_start
    el = f"(t-{s}-{tm}*gte(t\\,{tm0 + tm}))"
    q2c = rf"Q2 %{{eif\:floor((480-{el})/60)\:d}}\:%{{eif\:mod(floor(480-{el})\,60)\:d\:2}}"
    vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=520:y=10:text='{q2c}':enable='gte(t,{s}){tm_off}'")
    if no_board:  # passage 595 : vidéo filmée des tribunes, sans incrustation du tableau
        vf = ["drawbox=x=300:y=200:w=40:h=40:color=white@1:t=fill"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=0x1e6fa8:s=854x480:r=10:d={end}", "-vf", ",".join(vf), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=300)
    return q2_start


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pause", type=int, default=30)
    ap.add_argument("--pause-board", choices=["frozen", "blank"], default="frozen")
    ap.add_argument("--reimport-after-parts", action="store_true")
    ap.add_argument("--position", default="fin", help="placement de la partie ajoutée (fin, 1 = au début : Q0 avant le fichier)")
    ap.add_argument("--no-reimport", action="store_true", help="ajouter la partie sans réimporter le XML")
    ap.add_argument("--q3-codage", action="store_true",
                    help="partie Q3 avec un but de Granville à 30 s (2–1 → 3–1) ; XML réimporté avec ce but (Q3 7:30) et un but "
                         "de Lille à Q3 6:30, après la fin de la vidéo (codé au-delà de la vidéo)")
    ap.add_argument("--q1-coupe", type=int, default=0,
                    help="passage 593 : fin de Q1 non filmée (Q1 filmé de 1:30 à 1:30-(90-N)… : N s de Q1 seulement, puis "
                         "directement Q2 8:00, chrono plein)")
    ap.add_argument("--xlsx", choices=["", "classeur", "fichiers", "classeur-equipes"], default="",
                    help="passage 676 : feuilles / tableaux en Excel (comme sonde_deux_fichiers.py)")
    ap.add_argument("--sans-colonne-equipe", action="store_true",
                    help="passage 676 : avec --xlsx classeur-equipes, onglets sans colonne Equipe")
    ap.add_argument("--feuilles", choices=["", "juste", "ecart", "q3", "mt-juste", "mt-ecart", "q12"], default="",
                    help="passage 593 : feuilles par joueuse Q1.csv … Q4.csv importées ensuite (ecart : Granville 2 buts en Q1 ; "
                         "q3, passage 604 : Lille 1 but en Q3, après la fin de la vidéo ; passage 621 : mt-juste / mt-ecart = feuilles par "
                         "joueuse de MI-TEMPS MT1.csv / MT2.csv, mt-ecart : Granville 3 buts en MT1, 2 codés)")
    ap.add_argument("--tm-vide", type=int, default=0,
                    help="passage 594 : temps mort à Q2 7:40 (20 s après la reprise), bandeau entier vidé N s, chrono arrêté")
    ap.add_argument("--tm-exclusion", action="store_true",
                    help="passage 595 : avec --tm-vide N : exclusion de Granville #7 à Q2 7:45 (filmée), temps mort de Lille "
                         "codé à Q2 7:40 pendant l'exclusion (bandeau vidé N s), but de Lille à Q2 7:30 (15 s de jeu après "
                         "l'exclusion, 15 + N s de vidéo)")
    ap.add_argument("--sans-chrono", action="store_true",
                    help="passage 595 : timeline sans étiquette Clock (instants vidéo seulement, cas courant d'un export Sportscode)")
    ap.add_argument("--dater", action="store_true",
                    help="passage 595 : avec --sans-chrono : cliquer « Dater les actions du journal au tableau » après création")
    ap.add_argument("--tm-decalage", type=int, default=0,
                    help="passage 595 : avec --tm-exclusion : temps mort codé N s après le début du temps mort (bandeau vidé)")
    ap.add_argument("--sans-bandeau", action="store_true",
                    help="passage 595 : vidéo sans tableau incrusté (filmée des tribunes)")
    ap.add_argument("--tm-texte", action="store_true",
                    help="passage 595 : avec --tm-vide N : « TEMPS MORT LILLE » + décompte du temps mort à la place du bandeau")
    ap.add_argument("--tableaux", choices=["", "juste", "ecart", "mt-juste", "mt-ecart"], default="",
                    help="passage 617 : tableaux d'équipes par période equipes_q1.csv … q4 importés après les feuilles "
                         "(ecart : Granville 2 buts en Q1) ; passage 619 : mt-juste / mt-ecart = un seul tableau par mi-temps "
                         "equipes_mt.csv (mt-ecart : Granville 3 buts en MT1)")
    ap.add_argument("--duree", default="", help="durée de période réglée (minutes, ex. 8 ; passage 656, comme sonde_youtube_capture.py)")
    ap.add_argument("--q3-oubli", action="store_true", help="avec --q3-codage : but de Granville de Q3 (filmé) absent du XML")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    vid = out / "Match.mp4"
    lille = 30 if args.tm_exclusion else 40
    s = make_single(vid, args.pause, args.pause_board, args.q1_coupe or 90, args.tm_vide, lille, args.sans_bandeau, args.tm_texte)
    tm = args.tm_vide
    extra = []
    if args.tm_exclusion:
        from sonde_deux_fichiers import _instance
        extra = [_instance(s + 15, "Exclusion", [("Period", "Q2"), ("Clock", "7:45"), ("Team", "Granville"), ("Player", "7")]),
                 _instance(s + 20 + args.tm_decalage, "Timeout", [("Period", "Q2"), ("Clock", "7:40"), ("Team", "Lille")])]
    x = timeline([goal(30, 1, "1:00", "Granville", "4")] + extra
                 + [goal(s + lille + tm, 2, "7:30" if args.tm_exclusion else "7:20", "Lille", "9"),
                    goal(s + 70 + tm, 2, "6:50", "Granville", "7")])
    if args.sans_chrono:
        x = re.sub(rb"<label><group>Clock</group><text>[^<]*</text></label>", b"", x)
    (out / "Match.xml").write_bytes(x)

    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    email = f"sonde-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/register", data={"name": "Sonde", "email": email, "password": "password123"}, follow_redirects=False)
    data = {"team_name": "Granville", "opponent": "Lille", "video_url": ""}
    files = [("video_file", ("Match.mp4", vid.read_bytes(), "video/mp4")), ("files", ("Match.xml", x, "application/xml"))]
    t0 = time.time()
    r = client.post("/matches", data=data, files=files, follow_redirects=False)
    print("POST /matches", r.status_code, r.headers.get("location"), f"{time.time() - t0:.1f}s")
    if r.status_code >= 400 or "location" not in r.headers:
        (out / "post.txt").write_text(text_of(r.text))
        print(text_of(r.text)[:1500])
        return 1
    loc = r.headers["location"]
    mid = int(re.search(r"/matches/(\d+)", loc).group(1))
    pages = [("import", loc)]
    if args.duree:  # passage 656 : durée réglée comme par la page de codage (MatchStatSettings)
        from analytics.events import parse_period_length
        from db import SessionLocal
        from match_stats_models import MatchStatSettings
        from models import Match
        with SessionLocal() as db:
            m = db.get(Match, mid)
            row = db.query(MatchStatSettings).filter_by(match_id=mid).first()
            if row:
                row.period_s = parse_period_length(args.duree)
            else:
                db.add(MatchStatSettings(match_id=mid, owner_id=m.owner_id, period_s=parse_period_length(args.duree),
                                         overtime_s=0))
            db.commit()
        print("durée de période réglée", args.duree)
    if args.reimport_after_parts:
        q3 = out / "Q3.mp4"
        from sonde_deux_fichiers import make_video
        if args.position == "fin" and args.q3_codage:
            make_video(q3, 3, 480, [(0, 30, "2 - 1"), (30, 60, "3 - 1")], duration=60)
            q3s = s + 90
            x = timeline([goal(30, 1, "1:00", "Granville", "4"), goal(s + 40, 2, "7:20", "Lille", "9"),
                          goal(s + 70, 2, "6:50", "Granville", "7")]
                         + ([] if args.q3_oubli else [goal(q3s + 30, 3, "7:30", "Granville", "4")])
                         + [goal(q3s + 90, 3, "6:30", "Lille", "9")])
            (out / "Match_q3.xml").write_bytes(x)
        elif args.position == "fin":
            make_video(q3, 3, 480, [(0, 60, "2 - 1")], duration=60)
        else:  # partie placée avant : Q1 3:00 → 1:31 (début de Q1 oublié), score 0–0
            make_video(q3, 1, 180, [(0, 90, "0 - 0")], duration=89)
        r = client.post(f"/matches/{mid}/video/append", data={"position": args.position},
                        files=[("video_file", ("Q3.mp4", q3.read_bytes(), "video/mp4"))], follow_redirects=False)
        print("ajout partie", r.status_code, r.headers.get("location"))
        (out / "parties.txt").write_text(text_of(r.text))
        r = client if args.no_reimport else client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=[("files", ("Match.xml", x, "application/xml"))])
        if not args.no_reimport:
            print("réimport", r.status_code, r.url)
            (out / "reimport.txt").write_text(text_of(r.text))
    if args.dater:
        r = client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=True)
        print("dater", r.status_code, r.url)
        (out / "dater.txt").write_text(text_of(r.text))
    if args.feuilles.startswith("mt-"):  # passage 621 : feuilles par joueuse de MI-TEMPS (MT2 sans but)
        g4 = 2 if args.feuilles == "mt-ecart" else 1
        sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 2}\nGranville;7;1;2\nLille;9;1;2\n",
                  2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n"}
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [(f"MT{h}.csv", f"MT{h}", sheets[h]) for h in (1, 2)]))
        print("feuilles", r.status_code, r.url)
        (out / "feuilles.txt").write_text(text_of(r.text))
    elif args.feuilles:
        g4 = 2 if args.feuilles == "ecart" else 1
        sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 1}\nGranville;7;0;0\nLille;9;0;1\n",
                  2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nGranville;7;1;2\nLille;9;1;1\n",
                  3: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;{int(args.feuilles == 'q3')};{int(args.feuilles == 'q3')}\n",
                  4: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n"}
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [(f"Q{q}.csv", f"Q{q}", sheets[q])
                                                  for q in ((1, 2) if args.feuilles == "q12" else (1, 2, 3, 4))]))
        print("feuilles", r.status_code, r.url)
        (out / "feuilles.txt").write_text(text_of(r.text))
    if args.tableaux.startswith("mt-"):  # passage 619 : un tableau d'équipes par MI-TEMPS (mt-ecart : Granville 3 buts en MT1, 2 codés)
        g1 = 3 if args.tableaux == "mt-ecart" else 2
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                        files=_sheet_files(args, [("equipes_mt.csv", "Equipes", "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\n"
                                                   f"Buts;{g1};0;1;0\n")]))
        print("tableaux", r.status_code, r.url)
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
        (out / "tableaux.txt").write_text(text_of(r.text))
    pages += [("statistiques", f"/matches/{mid}/statistiques"), ("resultat", f"/matches/{mid}/analysis/result"),
              ("report", f"/matches/{mid}/analysis/report.html")]
    for name, url in pages:
        page = client.get(url)
        (out / f"{name}.html").write_text(page.text)
        (out / f"{name}.txt").write_text(text_of(page.text))
        print(name, page.status_code, len(page.text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
