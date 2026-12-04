"""Dossier de rapport du match, rangé à côté des vidéos (grille « controle_rapport_quart_temps »).

<dossier de la saison>\\Rapport_<match>\\
  00_LISEZ-MOI.html / .md     sommaire, état de chaque quart-temps, limites
  Q1\\ … Q4\\                 un dossier par quart-temps, mêmes noms partout
  Match_complet\\             les 4 quarts enchaînés (quand ils sont tous analysés)
Dans chaque dossier : rapport.html (autonome), rapport_tactique.html, scene3d.json + visualiseur_3d.html,
cartes\\, donnees\\, video_annotee_web.mp4 (si produite), controle_qualite.md (écrit par la relecture).
Les vidéos d'origine ne sont ni copiées ni déplacées.
"""
from __future__ import annotations

import base64
import csv
import html
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

QUARTER_DATA = ["resume.json", "joueuses.csv", "evenements.csv", "trajectoires.csv", "ballon.csv", "tactique.json"]
CHAIN_DATA = ["resume.json", "joueuses.csv", "evenements.csv", "trajectoires.csv", "ballon.csv", "tactique.json"]
VERDICTS = ("CONFORME", "PARTIEL", "À REFAIRE", "A REFAIRE")


def slug(name: str) -> str:
    s = re.sub(r"[^\w-]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    return s or "match"


def default_dest(video_dir: Path) -> Path:
    """« …\\Granville 2025 - 2026\\Kit_Granville_Windows\\GWP CNM\\Q1.mp4 » -> « …\\Granville 2025 - 2026\\Rapport_GWP_CNM ».
    Les dossiers techniques (Kit_…) sont remontés : le rapport se range dans le dossier de la saison."""
    video_dir = Path(video_dir)
    root = video_dir.parent
    while root.name.lower().startswith("kit_") and root.parent != root:
        root = root.parent
    return root / f"Rapport_{slug(video_dir.name)}"


def _copy(src: Path, dst: Path):
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size == src.stat().st_size and dst.stat().st_mtime >= src.stat().st_mtime:
        return True
    shutil.copy2(src, dst)
    return True


def viewer_html(scene_json: str, title: str, js: str, css: str) -> str:
    """Visionneuse 3D autonome : la scène est intégrée au fichier (s'ouvre sans serveur, double-clic)."""
    safe = scene_json.replace("</", "<\\/")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reconstitution 3D · {html.escape(title)}</title>
<style>body{{margin:0;font-family:system-ui,"Segoe UI",sans-serif;background:#0b1620;color:#e8f4f8}}main{{max-width:1100px;margin:0 auto;padding:16px}}
h1{{font-size:20px;margin:6px 0 4px}}p{{color:#9fb7c4;margin:0 0 10px;font-size:14px}}
.btn{{background:#1f7fb3;color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer}}
{css}</style></head><body><main>
<h1>Reconstitution 3D · {html.escape(title)}</h1>
<p>Glisser pour tourner, molette pour zoomer. Positions mesurées sur la vidéo (bassin 25 × 20 m).</p>
<div id="t3d-viewer" class="t3d-viewer" data-scene="">
  <canvas id="t3d-canvas" aria-label="Reconstitution 3D du bassin"></canvas>
  <div class="t3d-hud"><span class="t3d-chip" id="t3d-hud-t">t = 0 s</span><span class="t3d-chip" id="t3d-hud-b">ballon —</span></div>
  <div class="t3d-views"><button type="button" data-v="tribune" aria-pressed="true">Tribune</button><button type="button" data-v="dessus" aria-pressed="false">Dessus</button><button type="button" data-v="but" aria-pressed="false">Derrière le but</button></div>
</div>
<div class="t3d-transport"><button class="btn primary" type="button" id="t3d-play">Lecture</button>
<input type="range" id="t3d-seek" min="0" max="0" value="0" aria-label="Position"><span id="t3d-time" class="t3d-time">0,0 s</span>
<select id="t3d-speed" aria-label="Vitesse"><option value="0.5">×0,5</option><option value="1" selected>×1</option><option value="2">×2</option><option value="4">×4</option></select></div>
</main>
<script type="application/json" id="scene-data">{safe}</script>
<script>(function(){{var t=document.getElementById('scene-data').textContent;var u=URL.createObjectURL(new Blob([t],{{type:'application/json'}}));document.getElementById('t3d-viewer').setAttribute('data-scene',u);}})();</script>
<script>{js}</script>
</body></html>"""


def read_verdict(folder: Path) -> str:
    f = folder / "controle_qualite.md"
    if not f.exists():
        return ""
    txt = f.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Verdict\s*:\s*\**\s*(CONFORME|PARTIEL|À REFAIRE|A REFAIRE)", txt, re.I)
    if m:
        return m.group(1).upper()
    for v in VERDICTS:
        if v in txt.upper():
            return v
    return ""


def write_readme(dest: Path, title: str, rows: list[dict], limits: list[str]):
    """00_LISEZ-MOI (.md et .html) : sommaire, état de chaque dossier, verdict de la relecture."""
    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    md = [f"# {title}", "", f"*Mis à jour le {now}*", "",
          "| Dossier | Analyse | Relecture | Rapport |", "|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['dossier']} | {r['etat']} | {r['verdict'] or 'à relire'} | "
                  f"{('[rapport.html](' + r['dossier'] + '/rapport.html)') if r['rapport'] else '—'} |")
    md += ["", "## Contenu de chaque dossier", "",
           "- `rapport.html` : rapport lisible sans serveur (double-clic), imprimable en PDF.",
           "- `rapport_tactique.html` : analyse tactique détaillée.",
           "- `visualiseur_3d.html` : reconstitution 3D (la scène `scene3d.json` y est intégrée).",
           "- `cartes\\` : cartographies ; `donnees\\` : tableaux CSV et JSON pour Excel.",
           "- `controle_qualite.md` : verdict de la relecture (CONFORME / PARTIEL / À REFAIRE) et écarts.",
           "", "## Limites de mesure", ""] + [f"- {x}" for x in limits]
    (dest / "00_LISEZ-MOI.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    def links(r):
        d = html.escape(r["dossier"])
        out = [f'<a href="{d}/rapport.html">rapport</a>'] if r["rapport"] else ["—"]
        if r.get("viewer"):
            out.append(f'<a href="{d}/visualiseur_3d.html">3D</a>')
        if r["verdict"]:
            out.append(f'<a href="{d}/controle_qualite.md">contrôle</a>')
        return " · ".join(out)

    trs = "".join(
        f"<tr><td><b>{html.escape(r['dossier'])}</b></td><td>{html.escape(r['etat'])}</td>"
        f"<td class='v {slug(r['verdict'] or 'a_relire').lower()}'>{html.escape(r['verdict'] or 'à relire')}</td>"
        f"<td>{links(r)}</td></tr>" for r in rows)
    lis = "".join(f"<li>{html.escape(x)}</li>" for x in limits)
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{font-family:system-ui,"Segoe UI",sans-serif;max-width:900px;margin:30px auto;padding:0 20px;color:#14212e}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #dde5ec;padding:8px;text-align:left}}
.v.conforme{{color:#1b5e20;font-weight:700}}.v.partiel{{color:#8a5a00;font-weight:700}}.v.à_refaire,.v.a_refaire{{color:#b3261e;font-weight:700}}
.muted{{color:#5b6b7a}}</style></head><body>
<h1>{html.escape(title)}</h1><p class="muted">Mis à jour le {now}</p>
<table><tr><th>Dossier</th><th>Analyse</th><th>Relecture</th><th>Ouvrir</th></tr>{trs}</table>
<h2>Contenu de chaque dossier</h2><ul>
<li><b>rapport.html</b> : rapport lisible sans serveur, imprimable en PDF.</li>
<li><b>rapport_tactique.html</b> : analyse tactique détaillée.</li>
<li><b>visualiseur_3d.html</b> : reconstitution 3D (scène intégrée).</li>
<li><b>cartes</b> : cartographies ; <b>donnees</b> : tableaux CSV et JSON.</li>
<li><b>controle_qualite.md</b> : verdict de la relecture et écarts.</li></ul>
<h2>Limites de mesure</h2><ul>{lis}</ul></body></html>"""
    (dest / "00_LISEZ-MOI.html").write_text(page, encoding="utf-8")


def quarter_goals(res_dir: Path, label: str, length=25.0, width=20.0) -> dict:
    from match_chain import estimate_goals

    def rows(name):
        f = res_dir / name
        if not f.exists():
            return []
        with f.open(encoding="utf-8") as fh:
            sample = fh.read(2048)
            fh.seek(0)
            delim = ";" if sample.count(";") > sample.count(",") else ","
            return list(csv.DictReader(fh, delimiter=delim))
    ev = rows("evenements.csv")
    for e in ev:
        e.setdefault("partie", label)
        e["partie"] = e.get("partie") or label
    goals = estimate_goals(ev, rows("ballon.csv"), length, width)
    score = {}
    for g in goals:
        score[g["equipe"]] = score.get(g["equipe"], 0) + 1
    return {"score_estime": score, "score_estime_par_partie": {label: score}, "buts_estimes": goals}


def img_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode() if path.exists() else ""
