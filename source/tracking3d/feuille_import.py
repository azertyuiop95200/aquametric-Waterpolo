"""R116 : import d'une feuille de match ou de statistiques minute par minute, quelle que soit sa forme.

Toutes les sources donnent la même « feuille » que l'analyse sait déjà caler sur la vidéo (official_ids) :
  {"source", "match", "score_final": {"A", "B"}, "evenements": [{periode, chrono_restant, temps_jeu_s, equipe,
   numero, nom, type}], "effectifs": {"A": {"nom", "joueuses": {numero: nom}}, "B": …}, "score_quarts": […]}
Types gardés : but, but penalty, exclusion, faute penalty, temps mort, carton jaune (le reste est compté à part).

Sources lues :
  - JSON (format ci-dessus) ;
  - tableau (CSV, Excel converti en CSV par la page, codage AquaMetric) : colonnes reconnues par leur titre ;
  - texte (PDF lu par la page, page web enregistrée, copier-coller) : une ligne par action « 07:38 … n°11 … But » ;
  - résumé « Water Polo Stats » (game summary) : score par quart-temps et effectif, sans chronologie."""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from pathlib import Path

PERIOD_S = 480


def periode_fichier(name) -> int | None:
    """Période lue dans un nom de fichier : « Q2 », « Quart 1 », « 3 quart », « 4e quart-temps », « période 2 »…"""
    n = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    m = re.search(r"(?:^|[^a-z0-9])(?:q|qt|quart(?:[ _-]?temps)?|periode|period|quarter|per)[ _-]*([1-4])(?![0-9])", n) \
        or re.search(r"(?:^|[^0-9])([1-4])[ _-]*(?:e|er|ere|eme|nd|rd|th)?[ _-]*(?:quart|qt|periode|period|quarter)", n)
    return int(m.group(1)) if m else None
TYPES = ("but penalty", "but", "faute penalty", "exclusion", "temps mort", "carton jaune")


def _plain(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("_", " ").split())


def event_type(text, issue="") -> str | None:
    """Type officiel d'une action décrite librement (français / anglais, abréviations)."""
    t, i = _plain(text), _plain(issue)
    pen = bool(re.search(r"penal|5 ?m\b|5 metres|\bpen\b", t + " " + i))
    if t in ("tir", "shot") and i in ("but", "goal"):
        return "but penalty" if pen else "but"
    if re.search(r"\b(but|goal|buts|goals)\b", t) and not re.search(r"(rate|manque|miss|arret|save|contre|block)", t):
        return "but penalty" if pen else "but"
    if re.search(r"penalty concede|penalty concede|faute penal|penalty foul|5m foul|penalty_concede|pen concede|faute 5", t) \
            or (pen and re.search(r"faute|foul|concede|provoque", t)):
        return "faute penalty"
    if re.search(r"exclu|ejection|\bexc\b|\bex\b|20 ?s|brutal", t):
        return "exclusion"
    if re.search(r"temps mort|timeout|time out|\btm\b|temps_mort", t):
        return "temps mort"
    if re.search(r"carton|card|avertissement", t):
        return "carton jaune"
    return None


def _clock(v):
    """'07:38' -> (temps restant s) ; '7.38' et '7' acceptés."""
    s = str(v or "").strip().replace("'", ":").replace("’", ":").replace("h", ":")
    m = re.fullmatch(r"(\d{1,2})[:.,](\d{1,2})(?:[:.]\d+)?", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    if re.fullmatch(r"\d{1,3}", s):
        return int(s) * 60
    return None


def _ev(per, sec, elapsed, team, num, name, typ):
    per = int(per)
    if elapsed:
        tj = sec
        while tj >= PERIOD_S and per < 4:                   # minute du match (0–32) -> période
            tj -= PERIOD_S
            per += 1
        rest = max(0, PERIOD_S - tj)
    else:
        rest = min(PERIOD_S, sec)
        tj = PERIOD_S - rest
    try:
        num = int(num) if str(num or "").strip() not in ("", "-") else None
    except ValueError:
        num = None
    return {"periode": per, "chrono_restant": f"{rest // 60:02d}:{rest % 60:02d}", "temps_jeu_s": int(tj),
            "equipe": team, "numero": num, "nom": " ".join(str(name or "").split()), "type": typ}


def _team_of(v, names):
    """'A' / 'B' depuis un nom d'équipe, un sigle, « A », « domicile »… ; None si inconnu."""
    p = _plain(v)
    if p in ("a", "1", "home", "domicile", "locaux", "local"):
        return "A"
    if p in ("b", "2", "away", "exterieur", "visiteurs", "visiteur"):
        return "B"
    best = None
    for T in ("A", "B"):
        n = _plain(names.get(T))
        if not n or not p:
            continue
        ini = "".join(w[0] for w in n.split() if w not in ("de", "des", "du", "la", "le", "les"))
        if p == n or p in n or n in p or p == ini or (len(p) >= 3 and any(w.startswith(p) for w in n.split())):
            best = T if best is None else best
    return best


# ---------------------------------------------------------------- tableau
COLS = {"periode": ("periode", "per", "quart", "quarter", "q", "period", "qt", "mi temps"),
        "chrono": ("chrono", "temps", "time", "temps restant", "clock", "minute", "min", "time left", "heure", "temps de jeu"),
        "equipe": ("equipe", "team", "club", "camp"),
        "numero": ("numero", "n", "no", "#", "num", "bonnet", "cap", "n bonnet", "joueur", "joueuse", "player number"),
        "nom": ("nom", "name", "player", "joueuse nom", "joueur nom", "athlete", "nom joueuse"),
        "type": ("type", "action", "evenement", "event", "fait", "fait de jeu", "description"),
        "issue": ("issue", "resultat", "result", "outcome")}


def _header(row):
    cols = {}
    for k, h in enumerate(row):
        p = _plain(h).strip(" .:°")
        for key, names in COLS.items():
            if key not in cols and (p in names or (key == "chrono" and ("ecoule" in p or "elapsed" in p))):
                cols[key] = k
                break
    return cols


def from_table(rows, names=None):
    names = names or {}
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return None, ["tableau vide"]
    h = None
    for k, r in enumerate(rows[:10]):
        c = _header(r)
        if "type" in c and ("chrono" in c or "periode" in c):
            h = k
            cols = c
            break
    if h is None:
        return None, ["colonnes non reconnues : il faut au moins « période », « chrono » (ou « minute ») et « type » / « action »"]
    elapsed = "ecoule" in _plain(rows[h][cols["chrono"]]) or "elapsed" in _plain(rows[h][cols["chrono"]]) \
        or _plain(rows[h][cols["chrono"]]) in ("minute", "min") if "chrono" in cols else False
    team_vals, evs, other, warn = [], [], 0, []
    names = dict(names)
    for r in rows[h + 1:]:
        get = lambda key: (r[cols[key]] if key in cols and cols[key] < len(r) else "")  # noqa: E731
        typ = event_type(get("type"), get("issue"))
        if typ is None:
            other += 1
            continue
        sec = _clock(get("chrono"))
        per_raw = re.sub(r"\D", "", str(get("periode"))) or "1"
        if sec is None:
            other += 1
            continue
        num, name = get("numero"), get("nom")
        if "nom" not in cols and not re.fullmatch(r"\s*\d{1,2}\s*", str(num or "")):
            m = re.match(r"\s*#?(\d{1,2})\s*[-–.]?\s*(.*)", str(num or ""))
            num, name = (m.group(1), m.group(2)) if m else ("", num)
        if "numero" not in cols:
            m = re.match(r"\s*#?(\d{1,2})\b[\s.\-–]*(.*)", str(name or ""))
            if m:
                num, name = m.group(1), m.group(2)
        team_vals.append(get("equipe"))
        evs.append(_ev(int(per_raw[:1]), sec, elapsed, get("equipe"), num, name, typ))
    # équipes : les deux valeurs les plus fréquentes, la première rencontrée = A
    seen = [v for v in dict.fromkeys(str(v).strip() for v in team_vals) if v]
    if not names.get("A") and not names.get("B") and len(seen) >= 2 and not {_plain(s) for s in seen} <= {"a", "b"}:
        names = {"A": seen[0], "B": seen[1]}
    for e in evs:
        e["equipe"] = _team_of(e["equipe"], names) or "?"
    if other:
        warn.append(f"{other} ligne(s) sans action de la feuille (tirs, passes…) ou sans chrono : non utilisées pour le calage")
    return _sheet(evs, names, "tableau importé"), warn


# ---------------------------------------------------------------- texte libre
_PER = re.compile(r"(?:\b([1-4])\s*(?:e|er|ere|eme|nd|rd|th)?\s*(?:periode|quart|quarter|period|qt)\b)|"
                  r"(?:\b(?:periode|quart temps|quart|quarter|period)\s*([1-4])\b)|(?:^\s*q([1-4])\b)")
_LINE_CLOCK = re.compile(r"(?<![\d:])(\d{1,2})[:'](\d{2})(?![\d:])")


def from_text(text, names=None):
    names = dict(names or {})
    if "water-polo-stats" in text.lower() or "water polo stats" in text.lower():
        return from_wps_summary(text, names)
    per, evs, warn = 1, [], []
    lines = [l for l in text.splitlines() if l.strip()]
    given = dict(names)
    names = {}
    if True:                                         # « Équipe A – Équipe B » / « A vs B » dans les premières lignes
        for l in lines[:15]:
            m = re.match(r"\s*(.+?)\s+(?:-|–|vs\.?|contre)\s+(.+?)\s*$", l, re.I)
            if m and not _LINE_CLOCK.search(l) and len(m.group(1)) > 2 and len(m.group(2)) > 2 \
                    and not re.search(r"\d+\s*$", m.group(1)):
                names = {"A": m.group(1).strip(), "B": m.group(2).strip()}
                break
    names = names or given
    for l in lines:
        p = _plain(l)
        mp = _PER.search(p)
        mc = _LINE_CLOCK.search(l)
        typ = event_type(l)
        if mp and not (mc and typ):
            per = int(next(g for g in mp.groups() if g))
            continue
        if not (mc and typ):
            continue
        sec = int(mc.group(1)) * 60 + int(mc.group(2))
        rest = l[:mc.start()] + " " + l[mc.end():]
        mn = re.search(r"(?:n°|no\.?|#|\bn\s)\s*(\d{1,2})\b", rest, re.I) or re.search(r"(?<![\d:])\b(\d{1,2})\b(?![:\d'])", rest)
        num = mn.group(1) if mn else None
        name = re.sub(r"(?:n°|no\.?|#)?\s*\b\d{1,2}\b|[()\[\]|;,]", " ", rest)
        for w in ("but penalty", "but", "goal", "exclusion", "faute", "penalty", "temps mort", "timeout", "carton",
                  "jaune", "rouge", "ejection", "5m", "concede", "concédé", "provoqué", "définitive", "temporaire"):
            name = re.sub(rf"(?i)\b{re.escape(w)}\b", " ", name)
        team = None
        for nm in (names, given):
            for T in ("A", "B"):
                if team is None and nm.get(T) and re.search(rf"\b{re.escape(_plain(nm[T]))}\b", p):
                    team = T if nm is names or names is given else (_team_of(nm[T], names) or T)
                    name = re.sub(re.escape(nm[T]), " ", name, flags=re.I)
        name = " ".join(w for w in name.split() if re.search(r"[A-Za-zÀ-ÿ]", w) and w not in ("-", "–"))
        evs.append(_ev(per, sec, False, team or "?", num, name, typ))
    if not evs:
        return None, ["aucune action datée trouvée (il faut des lignes avec un chrono « mm:ss » et « but », « exclusion »…)"]
    return _sheet(evs, names, "texte importé"), warn


def from_wps_summary(text, names=None, fichier=""):
    """Résumé « Water Polo Stats » : score par quart-temps et effectif (pas de chronologie)."""
    lines = [l.rstrip() for l in text.splitlines() if l.strip()]
    nm = dict(names or {})
    mf = re.search(r"game-summary_(.+?)\.?vs[._](.+?)_\d{4}-\d{2}-\d{2}", fichier or "", re.I)
    if mf:                                           # « game-summary_Elite_.vs_CERCLE-DES-NAGEURS…_2026-11-19.pdf »
        nm = {"A": " ".join(re.split(r"[-_]+", mf.group(1))).strip(), "B": " ".join(re.split(r"[-_]+", mf.group(2))).strip()}
    elif not nm.get("A") and lines:
        parts = [p.strip() for p in re.split(r"\s{3,}", lines[0].strip()) if p.strip()]
        if len(parts) >= 2 and not re.search(r"watch|youtube", lines[0], re.I):
            nm = {"A": parts[0], "B": parts[-1]}
    score = {}
    for l in lines[:6]:
        m = re.match(r"\s*(\d+)\s+-\s+(\d+)\s*$", l)
        if m:
            score = {"A": int(m.group(1)), "B": int(m.group(2))}
            break
    quarts = [{"periode": int(a), "A": int(b), "B": int(c)} for a, b, c in re.findall(r"Q([1-4]):\s*(\d+)-(\d+)", text)]
    if quarts and not score:
        score = {"A": sum(q["A"] for q in quarts), "B": sum(q["B"] for q in quarts)}
    roster, table = {}, False
    for l in lines:
        if re.match(r"\s*#\s+Player\b", l):
            table = True
            continue
        if re.search(r"Defensive Statistics|Goalkeeper", l):
            table = False
        m = re.match(r"\s*(\d{1,2})\s+([A-Za-zÀ-ÿ][^\d→]*?)\s+\d", l) if table else None
        if m and len(m.group(2).split()) >= 2:
            roster.setdefault(m.group(1), " ".join(m.group(2).split()))
    sheet = _sheet([], nm, "résumé Water Polo Stats")
    sheet["score_final"] = score or sheet["score_final"]
    sheet["score_quarts"] = quarts
    if roster:
        sheet["effectifs"]["A"]["joueuses"] = roster
    return sheet, ["résumé sans chronologie : il donne les noms, le score et le score par quart-temps, mais ne recale pas les actions sur la vidéo"]


# ---------------------------------------------------------------- commun
def _sheet(evs, names, source):
    eff = {T: {"nom": names.get(T) or f"Équipe {T}", "joueuses": {}} for T in ("A", "B")}
    for e in evs:
        if e["equipe"] in eff and e.get("numero") and e.get("nom"):
            eff[e["equipe"]]["joueuses"].setdefault(str(e["numero"]), e["nom"])
    sc = {"A": sum(e["type"].startswith("but") and e["equipe"] == "A" for e in evs),
          "B": sum(e["type"].startswith("but") and e["equipe"] == "B" for e in evs)}
    evs.sort(key=lambda e: (e["periode"], e["temps_jeu_s"]))
    return {"source": source, "match": f"{eff['A']['nom']} – {eff['B']['nom']}", "score_final": sc,
            "chrono": "temps restant dans la période (8 min de jeu effectif)", "evenements": evs, "effectifs": eff}


def parse(content: str, kind: str, names=None, fichier=""):
    """kind : json | csv | text. Renvoie (feuille ou None, avertissements)."""
    if "water-polo-stats" in content.lower() or "water polo stats" in content.lower():
        return from_wps_summary(content, names, fichier)
    kind = (kind or "").lower()
    s = content.lstrip("\ufeff")
    if kind == "extranat":
        return from_extranat(json.loads(s), names)
    if kind == "json" or s.lstrip().startswith("{"):
        try:
            d = json.loads(s)
            if isinstance(d, dict) and "evenements" in d:
                d.setdefault("effectifs", {"A": {"nom": "Équipe A", "joueuses": {}}, "B": {"nom": "Équipe B", "joueuses": {}}})
                return d, []
            return None, ["JSON sans « evenements »"]
        except ValueError as e:
            return None, [f"JSON illisible : {e}"]
    if kind == "html" or re.search(r"<(html|table|body)\b", s[:4000], re.I):
        tables = re.findall(r"<table.*?</table>", s, re.I | re.S)
        for t in tables:                                  # un tableau d'actions dans la page ?
            rows = [[re.sub(r"<[^>]+>", " ", c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.I | re.S)]
                    for tr in re.findall(r"<tr.*?</tr>", t, re.I | re.S)]
            sheet, w = from_table(rows, names)
            if sheet and sheet["evenements"]:
                return sheet, w
        s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.I | re.S)
        s = re.sub(r"<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", " ", s)
        import html as _h
        s = _h.unescape(s)
        kind = "text"
    if kind == "csv" or (kind != "text" and s.count("\n") and (s.split("\n")[0].count(";") >= 2 or s.split("\n")[0].count(",") >= 2 or "\t" in s.split("\n")[0])):
        first = s.split("\n")[0]
        delim = max((";", ",", "\t"), key=first.count)
        rows = list(csv.reader(io.StringIO(s), delimiter=delim))
        sheet, w = from_table(rows, names)
        if sheet:
            return sheet, w
        if kind == "csv":
            return None, w
    return from_text(s, names)


def orient(sheet, team_a, team_b):
    """Met l'équipe A de la feuille du côté de l'équipe A du match (noms comparés) ; renvoie la feuille."""
    na, nb = sheet["effectifs"]["A"]["nom"], sheet["effectifs"]["B"]["nom"]
    if _team_of(team_a, {"A": nb, "B": ""}) == "A" or _team_of(team_b, {"A": na, "B": ""}) == "A":
        sw = {"A": "B", "B": "A"}
        for e in sheet["evenements"]:
            e["equipe"] = sw.get(e["equipe"], e["equipe"])
        sheet["effectifs"] = {"A": sheet["effectifs"]["B"], "B": sheet["effectifs"]["A"]}
        sheet["score_final"] = {"A": sheet["score_final"].get("B"), "B": sheet["score_final"].get("A")}
        for q in sheet.get("score_quarts") or []:
            q["A"], q["B"] = q.get("B"), q.get("A")
    return sheet


def summary(sheet) -> dict:
    evs = sheet.get("evenements") or []
    by = {}
    for e in evs:
        by.setdefault(e["type"], 0)
        by[e["type"]] += 1
    return {"equipes": [sheet["effectifs"]["A"]["nom"], sheet["effectifs"]["B"]["nom"]],
            "score": sheet.get("score_final"), "actions": len(evs), "par_type": by,
            "sans_equipe": sum(e["equipe"] not in ("A", "B") for e in evs),
            "periodes": sorted({e["periode"] for e in evs}), "score_quarts": sheet.get("score_quarts") or [],
            "joueuses": {T: len(sheet["effectifs"][T]["joueuses"]) for T in ("A", "B")}}


def save_for_job(job_dir, sheet, periode: int):
    d = dict(sheet, _periode=int(periode))
    (Path(job_dir) / "feuille_match.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- feuille FFN (extranat, PDF en colonnes)
_CODES = {"B": "but", "E": "exclusion", "P": "faute penalty", "TM": "temps mort", "CJ": "carton jaune",
          "EDA": "exclusion", "EDAP": "exclusion", "CR": "carton jaune"}


def from_extranat(items, names=None):
    """Feuille de match FFN (extranat feuille_match.php) lue par positions : (page, x, y, texte).
    Colonnes TEMPS / B / N / CODE / SCORE (B = bonnets blancs, 1re équipe listée ; N = bonnets noirs).
    Les actions se lisent colonne après colonne ; une période commence quand le chrono restant remonte."""
    it = [(float(x), float(y), str(t).strip()) for _, x, y, t in items if str(t).strip()]
    heads = sorted((x, y) for x, y, t in it if t == "TEMPS")
    if not heads:
        return None, ["feuille FFN : colonnes d'actions introuvables"]
    y0 = heads[0][1]
    cols = []
    for hx, _ in heads:
        bx = next((x for x, y, t in it if t == "B" and abs(y - y0) < 2 and hx < x < hx + 60), hx + 40)
        nx = next((x for x, y, t in it if t == "N" and abs(y - y0) < 2 and bx < x < bx + 30), bx + 14)
        cols.append((hx, bx, nx))
    team_names = [re.sub(r"^\s*Équipe\s*:\s*", "", t).strip() for x, y, t in sorted(it, key=lambda i: -i[1])
                  if t.startswith("Équipe")]
    nm = {"A": team_names[0] if team_names else "Équipe A", "B": team_names[1] if len(team_names) > 1 else "Équipe B"}
    # effectifs : lignes « IUF  NOM Prénom  année  n° » ; l'équipe B commence sous son titre « Équipe : »
    yB = next((y for x, y, t in it if t.startswith("Équipe") and nm["B"] in t), -1)
    roster = {"A": {}, "B": {}}
    for x, y, t in it:
        if 60 < x < 120 and re.search(r"[A-Z]{2,}", t) and not re.search(r"ENTRA|NOMS|Équipe", t):
            num = next((tt for xx, yy, tt in it if abs(yy - y) < 1 and 215 < xx < 232 and re.fullmatch(r"\d{1,2}", tt)), None)
            if num:
                roster["B" if y < yB else "A"][num] = " ".join(t.split())
    evs, per, last = [], 1, None
    for hx, bx, nx in cols:
        rows = sorted({round(y, 1) for x, y, t in it if abs(x - hx - 6) < 12 and re.fullmatch(r"\d'\d\d", t) and y < y0 - 2},
                      reverse=True)
        for y in rows:
            row = [(x, t) for x, yy, t in it if abs(yy - y) < 1.5 and hx - 5 < x < hx + 130]
            clock = next(t for x, t in row if re.fullmatch(r"\d'\d\d", t))
            code = next((t for x, t in row if t in _CODES and x > nx + 8), None)
            who = next(((x, t) for x, t in row if (re.fullmatch(r"\d{1,2}", t) or t == "X") and bx - 4 < x < nx + 8), None)
            if not code or not who:
                continue
            sec = int(clock[0]) * 60 + int(clock[2:4])
            if last is not None and sec > last + 20:
                per += 1
            last = sec
            team = "A" if abs(who[0] - bx) < abs(who[0] - nx) else "B"
            num = None if who[1] == "X" else int(who[1])
            e = _ev(min(per, 4), sec, False, team, num, roster[team].get(str(num), ""), _CODES[code])
            score = next((t for x, t in row if re.fullmatch(r"\d{1,2}-\d{1,2}", t)), "")
            if score:
                e["score"] = score
            evs.append(e)
    for i, e in enumerate(evs):                      # but marqué juste après une faute de penalty = but penalty
        if e["type"] == "but" and any(p["type"] == "faute penalty" and p["equipe"] != e["equipe"] and p["periode"] == e["periode"]
                                      and 0 <= e["temps_jeu_s"] - p["temps_jeu_s"] <= 8 for p in evs[max(0, i - 3):i]):
            e["type"] = "but penalty"
    sheet = _sheet(evs, nm, "feuille de match FFN (extranat)")
    for T in ("A", "B"):
        sheet["effectifs"][T]["joueuses"].update(roster[T])
    sheet["bonnets"] = {"A": "blancs", "B": "noirs"}
    return sheet, []
