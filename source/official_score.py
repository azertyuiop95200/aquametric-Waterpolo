"""Score officiel d'un match analysé, retrouvé dans le calendrier FFN déjà chargé (OfficialFixture).

Les noms d'équipes viennent des fichiers vidéo (« GWP CNM Q1.mp4 ») ou du titre du match : on accepte les
sigles (CNM = Cercle des Nageurs de Marseille) et les débuts de mots (« Granv » = Granville).
"""
from __future__ import annotations

import re
import unicodedata

STOP = {"de", "des", "du", "la", "le", "les", "et", "d", "l", "sur", "en"}
NOISE = {"q", "q1", "q2", "q3", "q4", "qt", "mt", "match", "mp4", "mov", "avi", "mkv", "video", "vs",
         "contre", "bonnets", "bonnet", "blancs", "bleus", "noirs", "verts", "jaunes", "equipe", "quart",
         "temps", "analyse", "tracking", "partie", "periode"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tokens(text: str) -> list[str]:
    out = []
    for t in _norm(text).split():
        if t in NOISE or t in STOP or t.isdigit() or re.fullmatch(r"q\d|\d+(er|e|eme)?", t) or len(t) < 2:
            continue
        if re.fullmatch(r"(19|20)\d\d", t):
            continue
        out.append(t)
    return out


def _initials(name: str) -> set[str]:
    words = _norm(name).split()
    sig = [w for w in words if w not in STOP]
    res = {"".join(w[0] for w in sig), "".join(w[0] for w in words)}
    # « Granville Water Polo » -> GWP ; « Cercle des Nageurs de Marseille » -> CNM / CDNDM
    return {r for r in res if len(r) >= 2}


ALIASES = {"wp": ["water", "polo"], "cn": ["cercle", "nageurs"], "us": ["union", "sportive"]}


def team_score(token: str, name: str) -> float:
    """Ressemblance d'un mot clé (issu des fichiers) avec un nom d'équipe officiel, 0 à 1."""
    words = [w for w in _norm(name).split() if w not in STOP]
    if not words or not token:
        return 0.0
    if token in _initials(name):
        return 1.0
    if token in words:
        return 1.0
    if len(token) >= 4 and any(w.startswith(token) or token.startswith(w) and len(w) >= 4 for w in words):
        return 0.9
    return 0.0


def find_fixture(db, texts: list[str], date_hint: str = ""):
    """Match officiel dont les deux équipes correspondent à deux mots clés distincts des textes.
    Renvoie (fixture, inversé) — inversé = la première équipe citée dans les fichiers est l'extérieur."""
    from models import OfficialFixture
    toks = []
    for t in texts:
        for k in tokens(t):
            if k not in toks:
                toks.append(k)
    if len(toks) < 2:
        return None
    best, best_s = None, 0.0
    rows = db.query(OfficialFixture).filter(OfficialFixture.home_score.isnot(None)).all()
    for fx in rows:
        sh = [team_score(k, fx.home_team) for k in toks]
        sa = [team_score(k, fx.away_team) for k in toks]
        for i, a in enumerate(sh):
            for j, b in enumerate(sa):
                if i == j or a < 0.9 or b < 0.9:
                    continue
                s = a + b + (0.05 if i < j else 0.0)
                if date_hint and date_hint[:7] in (fx.start_text or ""):
                    s += 0.1
                if s > best_s:
                    best, best_s = (fx, i > j), s
    return best


def official_score(db, texts: list[str], date_hint: str = "") -> dict | None:
    try:
        found = find_fixture(db, texts, date_hint)
    except Exception:  # noqa: BLE001 - base sans calendrier officiel : pas de score, pas de panne
        return None
    if not found:
        return None
    fx, _inv = found
    return {"domicile": fx.home_team, "exterieur": fx.away_team, "score_domicile": fx.home_score,
            "score_exterieur": fx.away_score, "date": fx.start_text, "competition": fx.competition,
            "saison": fx.season, "source": fx.source_url or "FFN"}
