"""Statistiques personnelles des joueuses, enregistrées à leur nom à chaque analyse vidéo (option).

Parcours :
1. une analyse Tracking 3D se termine (avec ou sans Gemini) ;
2. le match est retrouvé dans le calendrier officiel (OfficialFixture, API Leverade de la FFN)
   à partir des équipes et de la date ;
3. chaque bonnet suivi est relié à un nom grâce à la feuille de match officielle
   (OfficialPlayerMatchStat), sinon à l'effectif FFN (ScoutingPlayer) ou à l'effectif du club ;
4. si l'option est cochée au lancement, TOUT est automatique (aucune saisie, aucune validation) :
   une identité n'est retenue que si elle est prouvée (numéro lu sur le bonnet, numéro lu par
   Gemini sur plusieurs actions, ou gardienne unique de son équipe) ET que le nom figure sur la
   feuille de match / l'effectif ; sinon la piste reste anonyme et ne compte que pour l'équipe.
   Une ligne par analyse et par joueuse, jamais en double (relancer remplace ; deux analyses du
   même passage ne comptent qu'une fois) ;
5. la fiche joueuse affiche les moyennes par match, le détail de chaque match et les cartographies
   (zones occupées, déplacements, tirs et buts).

Les mesures vidéo appartiennent à l'utilisatrice qui a lancé l'analyse (visibles par elle seule) ;
les données officielles (feuilles de match FFN) sont publiques.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from db import Base, get_db
from models import OfficialFixture, Player, PlayerIntelligenceProfile, ScoutingPlayer, ScoutingTeam, Team, User

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
router = APIRouter()


class PlayerVideoMatchStat(Base):
    __tablename__ = "player_video_match_stats"
    __table_args__ = (UniqueConstraint("job_id", "profile_id", name="uq_player_video_job"), {"extend_existing": True})
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("player_intelligence_profiles.id"), index=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    match_key: Mapped[str] = mapped_column(String(255), index=True, default="")
    official_fixture_key: Mapped[str] = mapped_column(String(255), default="")
    match_label: Mapped[str] = mapped_column(String(255), default="")
    match_date: Mapped[str] = mapped_column(String(20), default="")
    competition: Mapped[str] = mapped_column(String(180), default="", index=True)
    season: Mapped[str] = mapped_column(String(40), default="", index=True)
    team_name: Mapped[str] = mapped_column(String(180), default="", index=True)
    opponent: Mapped[str] = mapped_column(String(180), default="")
    cap_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    player_label: Mapped[str] = mapped_column(String(20), default="")
    identity_source: Mapped[str] = mapped_column(String(80), default="")
    video_fp: Mapped[str] = mapped_column(String(64), default="")
    seg_start: Mapped[float] = mapped_column(Float, default=0.0)
    seg_end: Mapped[float] = mapped_column(Float, default=0.0)
    official_goals: Mapped[int | None] = mapped_column(Integer, nullable=True)
    official_exclusions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class TeamVideoMatchStat(Base):
    __tablename__ = "team_video_match_stats"
    __table_args__ = (UniqueConstraint("job_id", "team_name", name="uq_team_video_job"), {"extend_existing": True})
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    match_key: Mapped[str] = mapped_column(String(255), index=True, default="")
    match_label: Mapped[str] = mapped_column(String(255), default="")
    match_date: Mapped[str] = mapped_column(String(20), default="")
    competition: Mapped[str] = mapped_column(String(180), default="", index=True)
    season: Mapped[str] = mapped_column(String(40), default="", index=True)
    team_name: Mapped[str] = mapped_column(String(180), default="", index=True)
    opponent: Mapped[str] = mapped_column(String(180), default="")
    video_fp: Mapped[str] = mapped_column(String(64), default="")
    seg_start: Mapped[float] = mapped_column(Float, default=0.0)
    seg_end: Mapped[float] = mapped_column(Float, default=0.0)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


_READY = {"done": False}


def ensure_schema(bind):
    if _READY["done"]:
        return
    try:
        PlayerVideoMatchStat.__table__.create(bind, checkfirst=True)
        TeamVideoMatchStat.__table__.create(bind, checkfirst=True)
        _READY["done"] = True
    except Exception as exc:  # pragma: no cover
        print(f"[player_video_stats] schéma non vérifié : {exc}")


def _db(db: Session = Depends(get_db)):
    ensure_schema(db.get_bind())
    return db


# ------------------------------------------------------------------ correspondances
def _same_team(a: str, b: str) -> bool:
    try:
        from services.ffn_waterpolo import same_team
        return same_team(a or "", b or "")
    except Exception:  # pragma: no cover
        na, nb = (a or "").lower().strip(), (b or "").lower().strip()
        return bool(na) and (na == nb or na in nb or nb in na)


def _display(name: str) -> str:
    try:
        from services.ffn_waterpolo import display_name
        return display_name(name)
    except Exception:  # pragma: no cover
        return " ".join((name or "").split())


def video_fingerprint(path) -> str:
    """Empreinte d'un fichier vidéo (taille + premiers Mo) : reconnaît deux envois du même fichier."""
    if not path or not Path(path).exists():
        return ""
    h = hashlib.sha1(str(Path(path).stat().st_size).encode())
    with open(path, "rb") as fh:
        h.update(fh.read(2 * 1024 * 1024))
    return h.hexdigest()


def find_fixtures(db: Session, team_a: str, team_b: str, date: str | None = None, limit: int = 8):
    """Matchs officiels entre ces deux équipes (dans un sens ou dans l'autre), au plus près de la date."""
    rows = db.scalars(select(OfficialFixture)).all()
    out = []
    target = None
    if date:
        try:
            target = datetime.strptime(date[:10], "%Y-%m-%d")
        except ValueError:
            target = None
    for f in rows:
        if not ((_same_team(f.home_team, team_a) and _same_team(f.away_team, team_b))
                or (_same_team(f.home_team, team_b) and _same_team(f.away_team, team_a))):
            continue
        try:
            d = datetime.strptime((f.start_text or "")[:10], "%Y-%m-%d")
        except ValueError:
            d = None
        gap = abs((d - target).days) if (d and target) else None
        if target and (gap is None or gap > 3):
            continue
        out.append((gap if gap is not None else 999, -(d.timestamp() if d else 0), f))
    out.sort(key=lambda t: (t[0], t[1]))
    seen, res = set(), []
    for _, _, f in out:
        if f.external_key in seen:
            continue
        seen.add(f.external_key)
        res.append(f)
    return res[:limit]


def fixture_by_key(db: Session, key: str):
    if not key:
        return None
    return db.scalar(select(OfficialFixture).where(OfficialFixture.external_key == key))


def roster_for(db: Session, owner: User, team_name: str, fixture=None) -> dict:
    """{bonnet: (nom, source)} : feuille de match FFN > effectif du club > effectif FFN de la saison."""
    roster: dict[int, tuple[str, str]] = {}
    teams = [t for t in db.scalars(select(ScoutingTeam)).all() if _same_team(t.name, team_name)]
    for t in teams:
        for sp in db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.scouting_team_id == t.id)).all():
            if sp.cap_number is not None and sp.current_status != "not_seen_current_season":
                roster.setdefault(int(sp.cap_number), (sp.name, "effectif FFN"))
    if owner is not None:
        for team in db.scalars(select(Team).where(Team.owner_id == owner.id)).all():
            if _same_team(team.name, team_name):
                for p in db.scalars(select(Player).where(Player.team_id == team.id)).all():
                    if p.cap_number is not None:
                        roster[int(p.cap_number)] = (p.name, "effectif du club")
    if fixture is not None:
        try:
            from ffn_models import OfficialPlayerMatchStat
            for line in db.scalars(select(OfficialPlayerMatchStat).where(
                    OfficialPlayerMatchStat.external_key == fixture.external_key)).all():
                if line.cap_number is not None and _same_team(line.team_name, team_name):
                    roster[int(line.cap_number)] = (_display(line.player_name), "feuille de match FFN")
        except Exception:
            pass
    return roster


def official_line(db: Session, fixture, team_name: str, name: str):
    if fixture is None:
        return None
    try:
        from ffn_models import OfficialPlayerMatchStat
    except Exception:  # pragma: no cover
        return None
    key = " ".join(sorted(_display(name).lower().split()))
    for line in db.scalars(select(OfficialPlayerMatchStat).where(
            OfficialPlayerMatchStat.external_key == fixture.external_key)).all():
        if _same_team(line.team_name, team_name) and " ".join(sorted(_display(line.player_name).lower().split())) == key:
            return line
    return None


def get_or_create_profile(db: Session, name: str, club: str) -> PlayerIntelligenceProfile:
    name = _display(name).strip()[:180]
    prof = db.scalar(select(PlayerIntelligenceProfile).where(func.lower(PlayerIntelligenceProfile.canonical_name) == name.lower()))
    if prof:
        if club and not prof.current_club:
            prof.current_club = club[:180]
        return prof
    prof = PlayerIntelligenceProfile(canonical_name=name, current_club=(club or "")[:180], roster_status="video_identified",
                                     confidence_score=0.6,
                                     note="Fiche créée à partir d'une analyse vidéo et d'un effectif / feuille de match.")
    db.add(prof)
    db.flush()
    return prof


# ------------------------------------------------------------------ propositions et enregistrement
def _job_context(job):
    params = json.loads(job.params_json or "{}")
    a_name = job.team_a_name or params.get("team_a_name") or "Équipe A"
    b_name = job.team_b_name or params.get("team_b_name") or "Équipe B"
    attack_right = {"A": bool(params.get("team_a_defends_left", True)), "B": not bool(params.get("team_a_defends_left", True))}
    return params, {"A": a_name, "B": b_name}, attack_right


def resolve_identities(db: Session, owner: User, job, fixture, fusion) -> list[dict]:
    """Identités AUTOMATIQUES, sans aucune saisie. Une piste est identifiée seulement si :
    - son numéro est prouvé : lu sur le bonnet (vote OCR sur toute la piste), ou lu par Gemini
      sur au moins deux actions communes, ou c'est la seule gardienne suivie de son équipe
      (numéro de gardienne de la feuille de match / de l'effectif) ;
    - ET ce numéro correspond à un nom sur la feuille de match FFN, l'effectif du club ou l'effectif FFN.
    Deux pistes avec le même numéro dans la même équipe : seule la plus présente est retenue."""
    from tracking3d.ledger import load_outputs
    from tracking3d_routes import _dir
    _, names, _ = _job_context(job)
    out = load_outputs(_dir(job) / "resultats")
    sugg = (fusion or {}).get("identity_suggestions", {})
    rosters = {code: roster_for(db, owner, names[code], fixture) for code in ("A", "B")}
    rows = []
    for pid, r in sorted(out["players"].items()):
        team_name = r.get("equipe", "")
        code = "A" if team_name == names["A"] else ("B" if team_name == names["B"] else None)
        label = r.get("joueuse", "")
        cap, cap_src = None, ""
        if r.get("numero") not in (None, "", "None"):
            cap, cap_src = int(float(r["numero"])), "numéro lu sur le bonnet"
        elif label in sugg:
            cap, cap_src = int(sugg[label]), "numéro lu par Gemini"
        rows.append({"pid": pid, "label": label, "team_code": code, "team_name": team_name, "cap": cap,
                     "cap_source": cap_src, "presence": float(r.get("temps_presence_s") or 0)})
    # gardiennes : bonnet rouge = étiquette « G… » ; seule gardienne suivie de son équipe -> son numéro
    for code in ("A", "B"):
        gks = [r for r in rows if r["team_code"] == code and r["label"].startswith("G") and r["cap"] is None]
        gk_caps = [c for c in (1, 13) if c in rosters[code]]
        if len(gks) == 1 and gk_caps:
            gks[0].update(cap=gk_caps[0], cap_source="gardienne unique de l'équipe")
    # un numéro = une joueuse par équipe : la piste la plus présente l'emporte
    best = {}
    for r in rows:
        if r["cap"] is None or r["team_code"] is None:
            continue
        k = (r["team_code"], r["cap"])
        if k not in best or r["presence"] > best[k]["presence"]:
            best[k] = r
    for r in rows:
        name, src = "", ""
        if r["team_code"] and r["cap"] is not None and best.get((r["team_code"], r["cap"])) is r \
                and r["cap"] in rosters[r["team_code"]]:
            name, src = rosters[r["team_code"]][r["cap"]]
        r.update(name=name, name_source=src, identified=bool(name),
                 source=f"{r['cap_source']} · {src}" if name else "")
    return rows


def gemini_cap_rows(fusion, rows, names, rosters) -> list[dict]:
    """Bonnets vus seulement par Gemini (aucune piste suivie ne porte ce numéro) : actions sans mesures."""
    taken = {(r["team_code"], r["cap"]) for r in rows if r.get("identified")}
    caps = {}
    for e in (fusion or {}).get("events", []):
        if e.get("source") == "gemini" and e.get("compte") and e.get("bonnet_gemini") and e.get("team") in ("A", "B"):
            caps.setdefault((e["team"], int(e["bonnet_gemini"])), 0)
            caps[(e["team"], int(e["bonnet_gemini"]))] += 1
    out = []
    for (code, cap), n in caps.items():
        if (code, cap) in taken or cap not in rosters[code]:
            continue
        name, src = rosters[code][cap]
        out.append({"cap": cap, "team_code": code, "name": name, "source": f"numéro lu par Gemini · {src}", "n": n})
    return out


def video_creation_date(path) -> str:
    """Date d'enregistrement inscrite dans le fichier vidéo (téléphone, caméra), si présente."""
    import re
    import shutil
    import subprocess
    if not path or not Path(path).exists():
        return ""
    ff = shutil.which("ffmpeg")
    if not ff:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return ""
    try:
        r = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=30)
    except Exception:
        return ""
    m = re.search(r"creation_time\s*:\s*(\d{4}-\d{2}-\d{2})", r.stderr or "")
    return m.group(1) if m else ""


def auto_match(db: Session, job, names, today=None):
    """Match officiel trouvé sans saisie : date donnée au lancement > date inscrite dans la vidéo >
    match le plus proche avant la date d'envoi (10 jours au plus)."""
    from tracking3d_routes import _video_path
    params = json.loads(job.params_json or "{}")
    for date in (params.get("match_date"), video_creation_date(_video_path(job)) if job.mode != "youtube" else ""):
        if date:
            c = find_fixtures(db, names["A"], names["B"], date)
            if c:
                return c[0], date
    ref = today or (job.created_at.date() if job.created_at else datetime.now(timezone.utc).date())
    best = None
    for f in find_fixtures(db, names["A"], names["B"], None, limit=50):
        try:
            d = datetime.strptime((f.start_text or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        gap = (ref - d).days
        if -1 <= gap <= 10 and (best is None or gap < best[0]):
            best = (gap, f)
    return (best[1], best[1].start_text[:10]) if best else (None, params.get("match_date") or "")


def _match_identity(job, fixture, names, date_hint):
    if fixture is not None:
        label = f"{fixture.home_team} {fixture.home_score if fixture.home_score is not None else ''}–" \
                f"{fixture.away_score if fixture.away_score is not None else ''} {fixture.away_team}".replace(" –", " – ")
        return {"match_key": f"ffn:{fixture.external_key}", "official_fixture_key": fixture.external_key,
                "match_label": label.strip(), "match_date": (fixture.start_text or "")[:10],
                "competition": fixture.competition or "", "season": fixture.season or ""}
    date = (date_hint or "")[:10]
    teams = sorted([names["A"].lower(), names["B"].lower()])
    return {"match_key": f"local:{date}|{teams[0]}|{teams[1]}", "official_fixture_key": "",
            "match_label": f"{names['A']} – {names['B']}" + (f" ({date})" if date else ""),
            "match_date": date, "competition": "", "season": ""}


def save(db: Session, owner: User, job, fixture, rows: list[dict], fusion, date_hint: str = "") -> dict:
    """rows : [{pid, cap, name, team_code}] retenues. Remplace les lignes existantes de CETTE analyse."""
    from tracking3d.ledger import load_outputs, player_record
    from tracking3d_routes import _dir, _video_path
    params, names, attack_right = _job_context(job)
    calib = json.loads(job.calibration_json or "{}")
    pool = (float(calib.get("length", 25)), float(calib.get("width", 20)))
    out_dir = _dir(job) / "resultats"
    out = load_outputs(out_dir) if out_dir.exists() else {"players": {}, "traj": {}, "events": []}
    ident = _match_identity(job, fixture, names, date_hint or params.get("match_date") or "")
    fp = video_fingerprint(_video_path(job)) or (f"yt:{job.youtube_url}" if job.youtube_url else "")
    seg = (float(params.get("start_s", job.yt_start_s or 0)), float(params.get("end_s", job.yt_end_s or 0)))
    events = (fusion or {}).get("events", [])
    # une analyse = un jeu de lignes : on remplace celles de cette analyse (aucun doublon en relançant)
    for old in db.scalars(select(PlayerVideoMatchStat).where(PlayerVideoMatchStat.job_id == job.id,
                                                             PlayerVideoMatchStat.owner_id == owner.id)).all():
        db.delete(old)
    db.flush()
    saved, used = 0, set()
    for r in rows:
        name = " ".join((r.get("name") or "").split())
        code = r.get("team_code")
        if not name or code not in ("A", "B"):
            continue
        team_name = names[code]
        prof = get_or_create_profile(db, name, team_name)
        if prof.id in used:          # deux pistes vers la même joueuse : on garde la première
            continue
        used.add(prof.id)
        if r.get("pid") is not None:
            lab = out["players"].get(int(r["pid"]), {}).get("joueuse", "")
            rec = player_record(int(r["pid"]), out, label=lab, team_code=code, cap=r.get("cap"),
                                attack_right=attack_right[code], pool=pool, fusion_events=events)
        else:
            from tracking3d.ledger import cap_record
            lab = ""
            rec = cap_record(r["cap"], code, events)
        line = official_line(db, fixture, team_name, name)
        db.add(PlayerVideoMatchStat(
            owner_id=owner.id, profile_id=prof.id, job_id=job.id, **ident,
            team_name=team_name, opponent=names["B" if code == "A" else "A"], cap_number=r.get("cap"),
            player_label=lab, identity_source=(r.get("source") or "validé")[:80], video_fp=fp,
            seg_start=seg[0], seg_end=seg[1],
            official_goals=line.goals if line else None, official_exclusions=line.exclusions if line else None,
            data_json=json.dumps(rec, separators=(",", ":"))))
        saved += 1
    if out["players"]:
        _save_teams(db, owner, job, ident, names, fusion, out, fp, seg)
    db.commit()
    return {"saved": saved, **ident}


def _save_teams(db, owner, job, ident, names, fusion, out, fp, seg):
    for old in db.scalars(select(TeamVideoMatchStat).where(TeamVideoMatchStat.job_id == job.id,
                                                           TeamVideoMatchStat.owner_id == owner.id)).all():
        db.delete(old)
    db.flush()
    from tracking3d_routes import _dir
    resume = {}
    try:
        resume = json.loads((_dir(job) / "resultats" / "resume.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    poss = resume.get("possession_equipes", {})
    totals = (fusion or {}).get("totals", {})
    for code in ("A", "B"):
        team = names[code]
        rows = [r for r in out["players"].values() if r.get("equipe") == team]
        dist = sum(float(r.get("distance_m") or 0) for r in rows)
        t = totals.get(team, {})
        data = {"possession_pct": (poss.get(team) or {}).get("pct"), "passes": t.get("passes"), "tirs": t.get("tirs"),
                "buts": t.get("buts"), "pertes": t.get("pertes"), "autres_actions": t.get("autres"),
                "distance_totale_m": round(dist, 1), "joueuses_suivies": len(rows)}
        db.add(TeamVideoMatchStat(owner_id=owner.id, job_id=job.id, match_key=ident["match_key"],
                                  match_label=ident["match_label"], match_date=ident["match_date"],
                                  competition=ident["competition"], season=ident["season"], team_name=team,
                                  opponent=names["B" if code == "A" else "A"], video_fp=fp, seg_start=seg[0],
                                  seg_end=seg[1], data_json=json.dumps(data)))


def auto_save(job_id: int, session_factory) -> dict | None:
    """Option cochée : enregistre automatiquement, sans aucune saisie, les joueuses dont l'identité
    est prouvée. Appelé quand le tracking se termine et quand Gemini se termine (idempotent)."""
    from tracking3d_routes import Tracking3DGeminiRun, Tracking3DJob, _fusion_for
    db = session_factory()
    try:
        ensure_schema(db.get_bind())
        job = db.get(Tracking3DJob, job_id)
        if not job:
            return None
        params = json.loads(job.params_json or "{}")
        if not params.get("save_player_stats"):
            return None
        owner = db.get(User, job.owner_id)
        run = db.scalar(select(Tracking3DGeminiRun).where(Tracking3DGeminiRun.job_id == job.id))
        tracking_done = job.mode != "youtube" and job.status == "done"
        fusion = _fusion_for(job, run)
        _, names, _ = _job_context(job)
        fixture, date = auto_match(db, job, names)
        rows = resolve_identities(db, owner, job, fixture, fusion) if tracking_done else []
        keep = [r for r in rows if r["identified"]]
        rosters = {code: roster_for(db, owner, names[code], fixture) for code in ("A", "B")}
        keep += [dict(r, pid=None) for r in gemini_cap_rows(fusion, rows, names, rosters)]
        res = save(db, owner, job, fixture, keep, fusion, date)
        res["anonymes"] = sum(1 for r in rows if not r["identified"])
        return res
    finally:
        db.close()


# ------------------------------------------------------------------ lecture pour les fiches
def _records(rows):
    out = []
    for s in rows:
        rec = json.loads(s.data_json or "{}")
        rec.update(match_key=s.match_key, match_label=s.match_label, match_date=s.match_date,
                   competition=s.competition, season=s.season, team_name=s.team_name, opponent=s.opponent,
                   video_fp=s.video_fp, seg_start=s.seg_start, seg_end=s.seg_end,
                   created=s.created_at.timestamp() if s.created_at else 0,
                   official_goals=s.official_goals, official_exclusions=s.official_exclusions, job_id=s.job_id)
        out.append(rec)
    return out


def profile_summary(db: Session, profile_id: int, owner: User | None, competition: str = "", season: str = ""):
    if owner is None:
        return None
    ensure_schema(db.get_bind())
    from tracking3d.ledger import aggregate
    q = select(PlayerVideoMatchStat).where(PlayerVideoMatchStat.profile_id == profile_id,
                                           PlayerVideoMatchStat.owner_id == owner.id)
    if competition:
        q = q.where(PlayerVideoMatchStat.competition == competition)
    if season:
        q = q.where(PlayerVideoMatchStat.season == season)
    rows = db.scalars(q).all()
    if not rows:
        return None
    agg = aggregate(_records(rows))
    agg["competitions"] = sorted({r.competition for r in rows if r.competition})
    agg["seasons"] = sorted({r.season for r in rows if r.season})
    agg["caps"] = sorted({r.cap_number for r in rows if r.cap_number is not None})
    agg["svg"] = cartography_svg(agg)
    return agg


def cartography_svg(agg, L=25, W=20, scale=18):
    """SVG autonome : zones occupées (carte de chaleur), déplacements du plus long segment, tirs et buts.
    L'équipe attaque toujours vers la droite."""
    w, h = L * scale, W * scale
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Cartographie : zones, déplacements, tirs" '
             f'xmlns="http://www.w3.org/2000/svg" class="pvs-svg">',
             f'<rect width="{w}" height="{h}" fill="#13627a" rx="8"/>']
    heat = agg.get("heatmap")
    if heat:
        mx = max(max(r) for r in heat) or 1
        for i, row in enumerate(heat):
            for j, v in enumerate(row):
                if v <= 0:
                    continue
                a = round(0.12 + 0.75 * (v / mx) ** 0.6, 2)
                parts.append(f'<rect x="{j * scale}" y="{(W - 1 - i) * scale}" width="{scale}" height="{scale}" '
                             f'fill="#ffb347" fill-opacity="{a}"/>')
    for x, col in ((2, "#e0454a"), (5, "#ffd23f"), (6, "#3fbf6f"), (L / 2, "#ffffff"), (L - 6, "#3fbf6f"),
                   (L - 5, "#ffd23f"), (L - 2, "#e0454a")):
        parts.append(f'<line x1="{x * scale}" y1="0" x2="{x * scale}" y2="{h}" stroke="{col}" stroke-opacity=".7"/>')
    gy = (W / 2 - 1.5) * scale
    parts.append(f'<rect x="{w - 6}" y="{gy}" width="6" height="{3 * scale}" fill="#fff"/>')
    parts.append(f'<rect x="0" y="{gy}" width="6" height="{3 * scale}" fill="#fff" fill-opacity=".5"/>')
    path = agg.get("path") or []
    if len(path) > 1:
        pts = " ".join(f"{p[1] * scale:.1f},{(W - p[2]) * scale:.1f}" for p in path)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="#e8f4f8" stroke-width="1.5" stroke-opacity=".65" '
                     f'stroke-dasharray="4 3"/>')
    for s in agg.get("shots") or []:
        cx, cy = s["x"] * scale, (W - s["y"]) * scale
        col = {"but": "#3fbf6f", "cadré": "#ffd23f"}.get(s.get("issue"), "#e0454a")
        parts.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{w - 3}" y2="{(W / 2 - (s.get("but_y") or 0)) * scale:.1f}" '
                     f'stroke="{col}" stroke-opacity=".45"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{col}" stroke="#08202a" stroke-width="1.5"/>')
    parts.append("</svg>")
    return "".join(parts)


# ------------------------------------------------------------------ pages
def _user(request: Request, db: Session) -> User:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    return user


def _render(request, name, **ctx):
    return templates.TemplateResponse(request, name, {"request": request, "app_name": "AquaMetric", **ctx})


@router.get("/stats/joueuses", response_class=HTMLResponse)
def stats_page(request: Request, competition: str = "", season: str = "", team: str = "", db: Session = Depends(_db)):
    """Données collectées : moyennes par joueuse et par équipe, filtrables par compétition, saison, équipe."""
    from tracking3d.ledger import aggregate
    user = _user(request, db)
    q = select(PlayerVideoMatchStat).where(PlayerVideoMatchStat.owner_id == user.id)
    if competition:
        q = q.where(PlayerVideoMatchStat.competition == competition)
    if season:
        q = q.where(PlayerVideoMatchStat.season == season)
    if team:
        q = q.where(PlayerVideoMatchStat.team_name == team)
    rows = db.scalars(q).all()
    by_profile = {}
    for r in rows:
        by_profile.setdefault(r.profile_id, []).append(r)
    players = []
    for pid, rs in by_profile.items():
        prof = db.get(PlayerIntelligenceProfile, pid)
        agg = aggregate(_records(rs))
        players.append({"profile": prof, "team": rs[0].team_name, "caps": sorted({r.cap_number for r in rs if r.cap_number is not None}),
                        "n": agg["n_matches"], "avg": agg["average"], "tot": agg["totals"]})
    players.sort(key=lambda p: (-(p["n"]), p["profile"].canonical_name if p["profile"] else ""))
    tq = select(TeamVideoMatchStat).where(TeamVideoMatchStat.owner_id == user.id)
    if competition:
        tq = tq.where(TeamVideoMatchStat.competition == competition)
    if season:
        tq = tq.where(TeamVideoMatchStat.season == season)
    if team:
        tq = tq.where(TeamVideoMatchStat.team_name == team)
    teams = {}
    for t in db.scalars(tq.order_by(TeamVideoMatchStat.created_at.desc())).all():
        key = (t.team_name, t.match_key, t.video_fp, round(t.seg_start), round(t.seg_end))
        agg = teams.setdefault(t.team_name, {"seen": set(), "matches": set(), "sum": {}, "n_rows": 0})
        if key in agg["seen"]:
            continue
        agg["seen"].add(key)
        agg["matches"].add(t.match_key)
        agg["n_rows"] += 1
        for k, v in json.loads(t.data_json or "{}").items():
            if isinstance(v, (int, float)):
                agg["sum"][k] = agg["sum"].get(k, 0) + v
    team_rows = []
    for name, a in sorted(teams.items()):
        n = max(1, len(a["matches"]))
        team_rows.append({"team": name, "matches": len(a["matches"]),
                          "avg": {k: round(v / n, 1) for k, v in a["sum"].items() if k != "possession_pct"},
                          "possession_pct": round(a["sum"].get("possession_pct", 0) / max(1, a["n_rows"]), 1) if "possession_pct" in a["sum"] else None})
    all_rows = db.scalars(select(PlayerVideoMatchStat).where(PlayerVideoMatchStat.owner_id == user.id)).all()
    filters = {"competitions": sorted({r.competition for r in all_rows if r.competition}),
               "seasons": sorted({r.season for r in all_rows if r.season}),
               "teams": sorted({r.team_name for r in all_rows if r.team_name})}
    return _render(request, "player_video_stats.html", user=user, players=players, team_rows=team_rows,
                   filters=filters, sel={"competition": competition, "season": season, "team": team})
