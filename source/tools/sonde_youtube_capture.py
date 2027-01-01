"""Sonde de bout en bout (agent) : lien YouTube capturé par partage d'onglet (morceaux WebM) + feuilles, vraie analyse.

Usage (depuis source/, variables d'environnement de test neuves) :
  PYTHONPATH=. DATABASE_URL=sqlite:///$T/s.db UPLOAD_DIR=$T/up EVIDENCE_DIR=$T/ev \
      python tools/sonde_youtube_capture.py --out $T/sonde [--debut 0] [--feuilles juste|ecart] [--tableaux juste|ecart|mt-juste|mt-ecart]

Scénario : la capture (WebM VP8, 90 s de match lus à --vitesse, bandeau « GRANVILLE a - b LILLE » + chrono Q1 1:30 → 0:00) contient un but de
Granville à 30 s et un but de Lille à 60 s. Le lien porte « &t=<debut>s » ; /finish envoie source_start_second=<debut>.
Les pages Statistiques, Résultat et Rapport sont écrites dans --out (HTML + texte brut .txt).
Script non utilisé par l'application ni par les tests : outil de sonde réutilisable (passage 611, P3-1710).
"""
import argparse
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sonde_deux_fichiers import FONT, _clock_expr, _sheet_files, goal, text_of, timeline  # noqa: E402


def make_capture(path, start, layers, duration=90, period=1, vitesse=1.0):
    vf = ["drawbox=x=0:y=0:w=854:h=48:color=black@1:t=fill"]
    for t0, t1, score in layers:
        vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=20:y=10:text='GRANVILLE {score} LILLE'"
                  f":enable='between(t,{t0},{t1})'")
    vf.append(f"drawtext=fontfile={FONT}:fontsize=26:fontcolor=white:x=520:y=10:text='{_clock_expr(period, start)}'")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=0x1e6fa8:s=854x480:r=10:d={duration}", "-vf", ",".join(vf) + (f",setpts=PTS/{vitesse}" if vitesse != 1 else ""), "-r", "10", "-c:v", "libvpx",
                    "-deadline", "realtime", "-cpu-used", "8", "-b:v", "600k", "-an", str(path)],
                   check=True, timeout=300)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--debut", type=float, default=0.0, help="curseur YouTube (&t=) et source_start_second")
    ap.add_argument("--vitesse", type=float, default=2.0, help="lecture YouTube capturée (1 = normale, 2 = rapide x2)")
    ap.add_argument("--parties", type=int, choices=[1, 2], default=1,
                    help="2 : deux liens (Q1 : but de Granville à 30 s ; Q2 : but de Lille à 40 s), capturés l'un après l'autre")
    ap.add_argument("--lille-saut", action="store_true",
                    help="avec --parties 2 : la capture 2 commence déjà à 1 - 1 (but de Lille marqué dans le saut entre captures, passage 643)")
    ap.add_argument("--sans-but-lille", action="store_true", help="capture arrêtée à 50 s (avant le but de Lille)")
    ap.add_argument("--xml", action="store_true", help="importer une timeline Sportscode Q1.xml (2 buts) après la capture")
    ap.add_argument("--xml-decalage", type=int, default=0,
                    help="timeline codée sur un autre fichier : ses instants sont décalés de N s (avant) par rapport au lien")
    ap.add_argument("--xlsx", choices=["", "classeur", "fichiers", "classeur-equipes"], default="",
                    help="passage 676 : feuilles / tableaux en Excel (comme sonde_deux_fichiers.py)")
    ap.add_argument("--sans-colonne-equipe", action="store_true",
                    help="passage 676 : avec --xlsx classeur-equipes, onglets sans colonne Equipe")
    ap.add_argument("--feuilles", choices=["", "juste", "ecart", "mt-juste", "mt-ecart", "q12"], default="",
                    help="feuilles par joueuse par période Q1…Q4.csv ; mt-* (passage 622) : feuilles de MI-TEMPS MT1.csv / MT2.csv "
                         "(MT2 sans but ; mt-ecart : Granville 2 buts en MT1, 1 capturé)")
    ap.add_argument("--tableaux", choices=["", "juste", "ecart", "mt-juste", "mt-ecart"], default="",
                    help="tableaux d'équipes par période (equipes_q1…q4.csv) ; mt-* (passage 620) : un seul tableau par mi-temps "
                         "equipes_mt.csv (mt-ecart : Granville 2 buts en MT1, 1 capturé)")
    ap.add_argument("--recapture", choices=["", "courte-avant", "courte-apres"], default="",
                    help="partie 1 capturée deux fois : une capture arrêtée à 28 s (avant le but) AVANT ou APRÈS la capture complète")
    ap.add_argument("--recapture-partie", type=int, choices=[1, 2], default=1,
                    help="partie recapturée courte (2 : dernière partie de --parties 2, capture arrêtée à 28 s avant le but de Lille)")
    ap.add_argument("--avant-capture", action="store_true", help="importer feuilles/tableaux AVANT la capture")
    ap.add_argument("--lien-doublon", action="store_true",
                    help="avec --parties 2 : le lien 2 remontre toute la vidéo du lien 1 (même partie Q1 capturée deux fois, "
                         "passage 662) ; la timeline --xml n'a alors que le but de Granville")
    ap.add_argument("--duree-lien", action="store_true",
                    help="lien unique : la page de capture envoie la durée du lien lue par le lecteur (youtube_part_duration), "
                         "comme le vrai navigateur (passage 667)")
    ap.add_argument("--duree", default="", help="durée de période réglée (minutes, ex. 7 ; passage 652, lacune 651 (2))")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cap = out / "capture.webm"
    dur = 50 if args.sans_but_lille else 90
    caps = [cap]
    if args.parties == 2:
        make_capture(cap, 90, [(0, 30, "0 - 0"), (30, 90, "1 - 0")], duration=dur, vitesse=args.vitesse)
        cap2 = out / "capture2.webm"
        if args.lien_doublon:  # passage 662 : même vidéo Q1 capturée deux fois (lien 2 = lien 1)
            make_capture(cap2, 90, [(0, 30, "0 - 0"), (30, 90, "1 - 0")], duration=90, vitesse=args.vitesse)
        else:
            make_capture(cap2, 90, [(0, 90, "1 - 1")] if args.lille_saut else [(0, 40, "1 - 0"), (40, 90, "1 - 1")],
                         duration=90, vitesse=args.vitesse, period=2)
        caps.append(cap2)
    else:
        make_capture(cap, 90, [(0, 30, "0 - 0"), (30, 60, "1 - 0"), (60, 90, "1 - 1")], duration=dur, vitesse=args.vitesse)

    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    email = f"sonde-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/register", data={"name": "Sonde", "email": email, "password": "password123"}, follow_redirects=False)
    url = "https://www.youtube.com/watch?v=Guo_UU282pI" + (f"&t={int(args.debut)}s" if args.debut else "")
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Lille", "video_url": url},
                    follow_redirects=False)
    loc = r.headers.get("location", "")
    print("create", r.status_code, loc)
    mid = int(re.search(r"/matches/(\d+)", loc).group(1))
    if args.duree:  # passage 652 : durée réglée comme par la page de codage (MatchStatSettings), sans créer de codage
        from analytics.events import parse_period_length
        from db import SessionLocal
        from match_stats_models import MatchStatSettings
        from models import Match
        with SessionLocal() as db:
            m = db.get(Match, mid)
            db.add(MatchStatSettings(match_id=mid, owner_id=m.owner_id, period_s=parse_period_length(args.duree), overtime_s=0))
            db.commit()
        print("durée de période réglée", args.duree)
    if args.parties == 2:
        r = client.post(f"/matches/{mid}/youtube/parts", data={"links": url + "\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                        follow_redirects=False)
        print("parties", r.status_code, r.headers.get("location"))
        for k in (1, 2):
            r = client.post(f"/api/matches/{mid}/youtube/parts/{k}/duration", json={"duration_s": 90 + args.debut * (k == 1)})
            print("durée", k, r.status_code)
    (out / "capture_page.txt").write_text(text_of(client.get(loc).text))

    def imports():
        last = None
        if args.xml:
            o = int(args.debut) - args.xml_decalage  # instants de la timeline = instants de la vidéo YouTube (capture commencée à --debut)
            x = timeline([goal(o + 30, 1, "1:00", "Granville", "4"), goal(o + 60, 1, "0:30", "Lille", "9")]
                         if args.parties == 1 else [goal(o + 30, 1, "1:00", "Granville", "4")] if args.lien_doublon else
                         [goal(o + 30, 1, "1:00", "Granville", "4"), goal(o + 90 + 40, 2, "0:50", "Lille", "9")])
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=[("files", ("Q1.xml", x, "application/xml"))])
            print("xml", last.status_code, last.url)
            (out / "xml.txt").write_text(text_of(last.text))
        if args.feuilles.startswith("mt-"):  # passage 622 : feuilles par joueuse de MI-TEMPS (MT2 sans but)
            g4 = 2 if args.feuilles == "mt-ecart" else 1
            sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 1}\nLille;9;1;1\n",
                      2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nLille;9;0;0\n"}
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=_sheet_files(args, [(f"MT{h}.csv", f"MT{h}", sheets[h]) for h in (1, 2)]))
            print("feuilles", last.status_code, last.url)
            (out / "feuilles.txt").write_text(text_of(last.text))
        elif args.feuilles:
            g4 = 2 if args.feuilles == "ecart" else 1  # q12 (passage 676) : feuilles justes de Q1 et Q2 seulement
            lq = 1 if args.parties == 1 else 2  # période du but de Lille
            sheets = {q: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4 if q == 1 else 0};{g4 + 1 if q == 1 else 0}\n"
                         f"Lille;9;{int(q == lq)};{int(q == lq)}\n" for q in (1, 2, 3, 4)}
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=_sheet_files(args, [(f"Q{q}.csv", f"Q{q}", s) for q, s in sheets.items()
                                                         if args.feuilles != "q12" or q <= 2]))
            print("feuilles", last.status_code, last.url)
            (out / "feuilles.txt").write_text(text_of(last.text))
        if args.tableaux.startswith("mt-"):  # passage 620 : tableau d'équipes par MI-TEMPS (les buts capturés sont tous en MT1)
            g1 = 2 if args.tableaux == "mt-ecart" else 1
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=_sheet_files(args, [("equipes_mt.csv", "Equipes", "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\n"
                                                          f"Buts;{g1};0;1;0\n")]))
            print("tableaux", last.status_code, last.url)
            (out / "tableaux.txt").write_text(text_of(last.text))
        elif args.tableaux:
            goals = {1: ("2" if args.tableaux == "ecart" else "1", "1"), 2: ("0", "0"), 3: ("0", "0"), 4: ("0", "0")}
            if args.parties == 2:
                goals[1], goals[2] = (goals[1][0], "0"), ("0", "1")
            ext = "xlsx" if args.xlsx == "fichiers" else "csv"
            decl = [] if args.xlsx in ("classeur", "classeur-equipes") else [f"equipes_q{q}.{ext}={q}" for q in goals]
            last = client.post(f"/matches/{mid}/codage/import",
                               data={"mode": "ajouter", "periodes_fichiers": decl},
                               files=_sheet_files(args, [(f"equipes_q{q}.csv", f"Q{q}", f"Statistique;Granville;Lille\nButs;{g[0]};{g[1]}\n")
                                                         for q, g in goals.items()]))
            print("tableaux", last.status_code, last.url)
            (out / "tableaux.txt").write_text(text_of(last.text))

    if args.avant_capture:
        imports()
    plan = list(enumerate(caps, 1))
    if args.recapture:  # passage 613
        short = out / "capture_courte.webm"
        rp = args.recapture_partie if args.parties == 2 else 1  # passage 615 : partie 2 recapturée courte
        if rp == 2:
            make_capture(short, 90, [(0, 28, "1 - 0")], duration=28, vitesse=args.vitesse, period=2)
        else:
            make_capture(short, 90, [(0, 28, "0 - 0")], duration=28, vitesse=args.vitesse)
        plan = [(rp, short)] + plan if args.recapture == "courte-avant" else plan + [(rp, short)]
    for part, cfile in plan:
        form = {"source_start_second": str(args.debut if part == 1 else 0), "source_duration_seconds": "0",
                "playback_rate": str(args.vitesse), "parallel_segments": "1"}
        if args.parties == 2:
            form.update(youtube_part=str(part), youtube_part_duration=str(90 + args.debut * (part == 1)))
        elif args.duree_lien:
            form.update(youtube_part_duration=str(90 + args.debut))
        r = client.post(f"/matches/{mid}/analysis/browser-capture/session", data=form)
        if r.status_code != 200:
            print("session", part, r.status_code, r.text[:300])
            return 1
        sid = r.json()["session_id"]
        payload = cfile.read_bytes()
        split = max(96 * 1024, len(payload) // 4)
        for i, k in enumerate(range(0, len(payload), split)):
            r = client.post(f"/matches/{mid}/analysis/browser-capture/chunk", data={"session_id": sid, "index": str(i)},
                            files={"chunk": (f"capture-{i:05d}.webm", payload[k:k + split], "video/webm")})
            assert r.status_code == 200, r.text
        t0 = time.time()
        r = client.post(f"/matches/{mid}/analysis/browser-capture/finish", data={"session_id": sid, **form})
        body = r.json()
        print("finish", part, r.status_code, {k: body.get(k) for k in ("ok", "accepted", "analysis_percent", "detail")})
        if body.get("status_url"):
            status = client.get(body["status_url"]).json()
            print("status", (status.get("progress") or {}).get("status"), f"{time.time() - t0:.1f}s")
    if not args.avant_capture:
        imports()
    for name, u in (("statistiques", f"/matches/{mid}/statistiques"), ("resultat", f"/matches/{mid}/analysis/result"),
                    ("report", f"/matches/{mid}/analysis/report.html"), ("suivi", f"/matches/{mid}/suivi"), ("coach", f"/matches/{mid}/report"),
                    ("coach_json", f"/matches/{mid}/report.json"), ("autonomie", f"/matches/{mid}/autonomy")):
        page = client.get(u)
        (out / f"{name}.html").write_text(page.text)
        (out / f"{name}.txt").write_text(text_of(page.text))
        print(name, page.status_code, len(page.text))
    z = client.get(f"/matches/{mid}/analysis/export.zip")  # passage 692 : dossier ZIP (00_README.txt, youtube_parts.csv…)
    if z.status_code == 200:
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
            zf.extractall(out / "zip")
            print("zip", sorted(zf.namelist()))
    else:
        print("zip", z.status_code)
    return 0


if __name__ == "__main__":
    sys.exit(main())
