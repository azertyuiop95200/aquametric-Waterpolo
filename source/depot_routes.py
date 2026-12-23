"""R116 : dépôt des vidéos (fichiers glissés dans la page), des liens vidéo, et des feuilles de match ou
statistiques minute par minute (fichier ou lien), intégrées automatiquement à l'analyse."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db import get_db

router = APIRouter()
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}


def dossier_depots() -> Path:
    base = os.getenv("AQUAMETRIC_DEPOT_DIR")
    return Path(base) if base else Path.home() / "Videos" / "AquaMetric dépôts"


def _propre(nom: str, defaut: str) -> str:
    nom = re.sub(r"[^\w .()-]+", " ", nom or "", flags=re.UNICODE)
    return " ".join(nom.split()).strip(" .")[:90] or defaut


def _user(request, db):
    from local_start_routes import local_user
    return local_user(request, db)


@router.post("/analyser/depot/video")
async def depot_video(request: Request, nom: str, dossier: str = "", db: Session = Depends(get_db)):
    """Le fichier vidéo arrive tel quel dans le corps de la requête (lu par morceaux, jamais en mémoire entière)."""
    _user(request, db)
    ext = Path(nom).suffix.lower()
    if ext not in VIDEO_EXT:
        raise HTTPException(status_code=400, detail=f"Format non pris en charge : {nom} (mp4, mov, m4v, webm, mkv, avi).")
    d = dossier_depots() / _propre(dossier, "Match")
    d.mkdir(parents=True, exist_ok=True)
    stem = _propre(Path(nom).stem, "video")
    f, n = d / f"{stem}{ext}", 2
    while f.exists():                                   # ne jamais écraser un dépôt précédent
        f, n = d / f"{stem} ({n}){ext}", n + 1
    tmp = f.with_suffix(f.suffix + ".part")
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for chunk in request.stream():
                fh.write(chunk)
                size += len(chunk)
        if size < 1000:
            raise HTTPException(status_code=400, detail="Fichier vide ou incomplet.")
        os.replace(tmp, f)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return {"chemin": str(f), "nom": f.name, "octets": size}


def _fetch(url: str, positions: bool = False) -> tuple[str, str]:
    """Contenu d'un lien de feuille : Google Sheets (export CSV), CSV/JSON en ligne, page web. Pas de contournement :
    un site qui refuse la lecture automatique renvoie un message pour déposer le fichier à la place."""
    import httpx
    u = url.strip()
    m = re.search(r"docs\.google\.com/spreadsheets/d/([\w-]+)(?:.*?[#&?]gid=(\d+))?", u)
    if m:
        u = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv" + (f"&gid={m.group(2)}" if m.group(2) else "")
    if not re.match(r"https?://", u):
        raise ValueError("Le lien doit commencer par http:// ou https://")
    try:
        r = httpx.get(u, follow_redirects=True, timeout=25,
                      headers={"User-Agent": "Mozilla/5.0 AquaMetric (lecture d'une feuille demandee par l'utilisatrice)"})
    except httpx.HTTPError as e:
        raise ValueError(f"Lien injoignable : {e}") from None
    if r.content[:5] == b"%PDF-":                       # feuille en PDF (ex. extranat feuille_match.php)
        from tracking3d.pdf_texte import pdf_items, pdf_text
        if positions:
            return json.dumps(pdf_items(r.content), ensure_ascii=False), "positions"
        txt = pdf_text(r.content)[0]
        if "RAPPORT DE MATCH - WATER-POLO" in txt:      # feuille FFN en colonnes : lue par positions
            return json.dumps(pdf_items(r.content), ensure_ascii=False), "extranat"
        return txt, "text"
    body = r.text
    if r.status_code in (401, 403, 429) or re.search(r"V[ée]rification de votre navigateur|captcha|Just a moment", body[:5000], re.I):
        raise ValueError("Ce site refuse la lecture automatique. Ouvrez la page dans votre navigateur, puis Ctrl+P → "
                         "« Enregistrer au format PDF » (ou Ctrl+S), et déposez le fichier ici.")
    if r.status_code >= 400:
        raise ValueError(f"Le site répond {r.status_code}.")
    ct = r.headers.get("content-type", "")
    kind = "json" if "json" in ct else "csv" if ("csv" in ct or "format=csv" in u) else "html" if "html" in ct else ""
    return body, kind


@router.post("/analyser/depot/feuille")
async def depot_feuille(request: Request, db: Session = Depends(get_db)):
    """Corps JSON : {contenu, type (json|csv|html|text), lien, equipe_a, equipe_b}. Renvoie la feuille comprise
    et son résumé, à confirmer avant de l'utiliser."""
    from tracking3d import feuille_import as fi
    _user(request, db)
    b = await request.json()
    names = {"A": (b.get("equipe_a") or "").strip(), "B": (b.get("equipe_b") or "").strip()}
    names = {k: v for k, v in names.items() if v and v not in ("Équipe A", "Équipe B")}
    try:
        content, kind = (b.get("contenu") or ""), (b.get("type") or "")
        if b.get("lien") and not content:
            content, k2 = _fetch(b["lien"], positions=b.get("brut") == 2)
            kind = kind or k2
        if not content.strip():
            raise ValueError("Rien à lire : déposez un fichier, collez le texte ou donnez un lien.")
        if b.get("brut"):                                 # texte lu, pour contrôle
            return {"ok": True, "texte": content[:60000], "type": kind}
        sheet, warn = fi.parse(content, kind, names)
    except ValueError as e:
        return JSONResponse({"ok": False, "erreur": str(e)})
    if not sheet:
        return JSONResponse({"ok": False, "erreur": " ; ".join(warn) or "feuille non comprise"})
    if b.get("lien"):
        sheet["source"] = b["lien"]
    if names.get("A") and names.get("B"):
        sheet = fi.orient(sheet, names["A"], names["B"])
    return {"ok": True, "feuille": sheet, "resume": fi.summary(sheet), "avertissements": warn}


@router.post("/analyser/depot/feuille-fichier")
async def depot_feuille_fichier(request: Request, nom: str, equipe_a: str = "", equipe_b: str = "", db: Session = Depends(get_db)):
    """Le fichier de la feuille arrive tel quel : PDF et Excel sont lus ici (sans bibliothèque à installer)."""
    from tracking3d import feuille_import as fi
    from tracking3d.pdf_texte import pdf_text, xlsx_rows
    _user(request, db)
    data = await request.body()
    if len(data) > 60 * 1024 * 1024:
        return JSONResponse({"ok": False, "erreur": "Fichier trop gros pour une feuille de match (plus de 60 Mo)."})
    names = {"A": equipe_a.strip(), "B": equipe_b.strip()}
    names = {k: v for k, v in names.items() if v and v not in ("Équipe A", "Équipe B")}
    ext = Path(nom).suffix.lower()
    links = []
    try:
        if data[:5] == b"%PDF-":
            content, links = pdf_text(data)
            kind = "text"
            if "RAPPORT DE MATCH - WATER-POLO" in content:
                from tracking3d.pdf_texte import pdf_items
                content, kind = json.dumps(pdf_items(data), ensure_ascii=False), "extranat"
            if len(content.strip()) < 20:
                return JSONResponse({"ok": False, "erreur": "Ce PDF ne contient pas de texte lisible (feuille scannée ?) : "
                                     "déposez plutôt la page web enregistrée, un fichier Excel/CSV, ou collez le texte."})
        elif data[:2] == b"PK" and ext in (".xlsx", ".xlsm", ""):
            import csv as _csv
            import io as _io
            buf = _io.StringIO()
            _csv.writer(buf, delimiter=";").writerows(xlsx_rows(data))
            content, kind = buf.getvalue(), "csv"
        elif ext in (".xls", ".ods", ".numbers"):
            return JSONResponse({"ok": False, "erreur": "Format de tableur non lu : enregistrez le fichier en .xlsx ou en .csv puis déposez-le."})
        else:
            try:
                content = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = data.decode("cp1252", "replace")
            kind = {".json": "json", ".csv": "csv", ".tsv": "csv", ".html": "html", ".htm": "html"}.get(ext, "")
        sheet, warn = fi.parse(content, kind, names, nom)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "erreur": f"Lecture impossible : {e}"})
    if not sheet:
        return JSONResponse({"ok": False, "erreur": " ; ".join(warn) or "feuille non comprise", "liens": links})
    if names.get("A") and names.get("B"):
        sheet = fi.orient(sheet, names["A"], names["B"])
    sheet["source"] = nom
    return {"ok": True, "feuille": sheet, "resume": fi.summary(sheet), "avertissements": warn, "liens": links}


def _periode(job, i):
    m = re.search(r"(?:\bQ|p[ée]riode\s*|quart\s*)(\d)", job.title or job.video_name or "", re.I)
    return int(m.group(1)) if m else i + 1


def attach_sheet(jobs, sheet, team_a="", team_b=""):
    """Feuille confirmée -> chaque quart-temps la reçoit avec sa période ; une copie est gardée pour les
    prochains matchs entre ces équipes (tracking3d/data/feuilles)."""
    from tracking3d import feuille_import as fi
    from tracking3d_routes import _dir
    if team_a and team_b:
        sheet = fi.orient(sheet, team_a, team_b)
    for i, j in enumerate(sorted(jobs, key=lambda j: (j.title or ""))):
        fi.save_for_job(_dir(j), sheet, _periode(j, i))
    try:
        d = Path(fi.__file__).resolve().parent / "data" / "feuilles"
        d.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "_", fi._plain(sheet.get("match") or "match"))[:60].strip("_") or "match"
        (d / f"{slug}.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return sheet


@router.post("/analyser/match/{match_id}/feuille")
async def match_sheet(match_id: int, request: Request, db: Session = Depends(get_db)):
    """Ajoute (ou remplace) la feuille d'un match déjà analysé ; les quart-temps sont ensuite relus par la page."""
    from local_start_routes import _match_or_404
    from tracking3d_routes import Tracking3DJob
    user = _user(request, db)
    m = _match_or_404(db, user, match_id)
    b = await request.json()
    sheet = b.get("feuille")
    if not isinstance(sheet, dict) or "evenements" not in sheet:
        raise HTTPException(status_code=400, detail="feuille manquante")
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None]
    attach_sheet(jobs, sheet, m.team_a_name, m.team_b_name)
    return {"ok": True, "a_relire": [j.id for j in jobs if j.status == "done"]}
