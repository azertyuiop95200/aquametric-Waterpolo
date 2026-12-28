"""Sonde de bout en bout (agent) : lien YouTube capturé par partage d'onglet (morceaux WebM) + feuilles, vraie analyse.

Usage (depuis source/, variables d'environnement de test neuves) :
  PYTHONPATH=. DATABASE_URL=sqlite:///$T/s.db UPLOAD_DIR=$T/up EVIDENCE_DIR=$T/ev \
      python tools/sonde_youtube_capture.py --out $T/sonde [--debut 0] [--feuilles juste|ecart] [--tableaux juste|ecart]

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
from sonde_deux_fichiers import FONT, _clock_expr, goal, text_of, timeline  # noqa: E402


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
    ap.add_argument("--sans-but-lille", action="store_true", help="capture arrêtée à 50 s (avant le but de Lille)")
    ap.add_argument("--xml", action="store_true", help="importer une timeline Sportscode Q1.xml (2 buts) après la capture")
    ap.add_argument("--xml-decalage", type=int, default=0,
                    help="timeline codée sur un autre fichier : ses instants sont décalés de N s (avant) par rapport au lien")
    ap.add_argument("--feuilles", choices=["", "juste", "ecart"], default="")
    ap.add_argument("--tableaux", choices=["", "juste", "ecart"], default="")
    ap.add_argument("--avant-capture", action="store_true", help="importer feuilles/tableaux AVANT la capture")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cap = out / "capture.webm"
    dur = 50 if args.sans_but_lille else 90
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
    (out / "capture_page.txt").write_text(text_of(client.get(loc).text))

    def imports():
        last = None
        if args.xml:
            o = int(args.debut) - args.xml_decalage  # instants de la timeline = instants de la vidéo YouTube (capture commencée à --debut)
            x = timeline([goal(o + 30, 1, "1:00", "Granville", "4"), goal(o + 60, 1, "0:30", "Lille", "9")])
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=[("files", ("Q1.xml", x, "application/xml"))])
            print("xml", last.status_code, last.url)
            (out / "xml.txt").write_text(text_of(last.text))
        if args.feuilles:
            g4 = 2 if args.feuilles == "ecart" else 1
            sheets = {1: f"Equipe;Bonnet;Buts;Tirs\nGranville;4;{g4};{g4 + 1}\nLille;9;1;1\n"}
            for q in (2, 3, 4):
                sheets[q] = "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nLille;9;0;0\n"
            last = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                               files=[("files", (f"Q{q}.csv", s.encode(), "text/csv")) for q, s in sheets.items()])
            print("feuilles", last.status_code, last.url)
            (out / "feuilles.txt").write_text(text_of(last.text))
        if args.tableaux:
            goals = {1: ("2" if args.tableaux == "ecart" else "1", "1"), 2: ("0", "0"), 3: ("0", "0"), 4: ("0", "0")}
            last = client.post(f"/matches/{mid}/codage/import",
                               data={"mode": "ajouter", "periodes_fichiers": [f"equipes_q{q}.csv={q}" for q in goals]},
                               files=[("files", (f"equipes_q{q}.csv", f"Statistique;Granville;Lille\nButs;{g[0]};{g[1]}\n"
                                                 .encode(), "text/csv")) for q, g in goals.items()])
            print("tableaux", last.status_code, last.url)
            (out / "tableaux.txt").write_text(text_of(last.text))

    if args.avant_capture:
        imports()
    form = {"source_start_second": str(args.debut), "source_duration_seconds": "0", "playback_rate": str(args.vitesse),
            "parallel_segments": "1"}
    sid = client.post(f"/matches/{mid}/analysis/browser-capture/session", data=form).json()["session_id"]
    payload = cap.read_bytes()
    split = max(96 * 1024, len(payload) // 4)
    for i, k in enumerate(range(0, len(payload), split)):
        r = client.post(f"/matches/{mid}/analysis/browser-capture/chunk", data={"session_id": sid, "index": str(i)},
                        files={"chunk": (f"capture-{i:05d}.webm", payload[k:k + split], "video/webm")})
        assert r.status_code == 200, r.text
    t0 = time.time()
    r = client.post(f"/matches/{mid}/analysis/browser-capture/finish",
                    data={"session_id": sid, **form})
    body = r.json()
    print("finish", r.status_code, {k: body.get(k) for k in ("ok", "accepted", "analysis_percent")})
    status = client.get(body["status_url"]).json()
    print("status", (status.get("progress") or {}).get("status"), f"{time.time() - t0:.1f}s")
    if not args.avant_capture:
        imports()
    for name, u in (("statistiques", f"/matches/{mid}/statistiques"), ("resultat", f"/matches/{mid}/analysis/result"),
                    ("report", f"/matches/{mid}/analysis/report.html"), ("suivi", f"/matches/{mid}/suivi")):
        page = client.get(u)
        (out / f"{name}.html").write_text(page.text)
        (out / f"{name}.txt").write_text(text_of(page.text))
        print(name, page.status_code, len(page.text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
