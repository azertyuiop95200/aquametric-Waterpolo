"""Analyse tactique à partir des trajectoires (mètres) et des actions détectées.

Références (opérationnalisation des définitions) :
- Situations de jeu (égalité, contre-attaque, supériorité, transition), arrangements offensifs
  (6c6, 4:2 et 3:3 en supériorité, avant-centre à 2-3 m du but) : Lupo, Condello & Tessitore
  (2012), J Sports Sci Med 11:516-525.
- Systèmes défensifs : pressing (homme à homme serré), zone statique, zone-pressing
  (J Sports Sci Med 14:84) ; zone « M » / lâcher sur la pointe et zone « Brescia »
  (deux défenseuses de part et d'autre de l'avant-centre) d'après la pratique des entraîneurs
  internationaux (CWPA 2025, analyses des JO 2020).
- Postes : avant-centre (pointe / hole-set), deux ailières sur la ligne des 2 m, deux demis
  (« flats ») vers 5 m, une arrière (« point ») ; formations 3-3, arc/parapluie, 4-2.
- Contrôle de l'espace : cellules de Voronoï dans un rectangle de 15 m x 8 m devant le but,
  attaquantes contre défenseuses + gardienne (Hochstein, Hohenstein & Hohmann 2022, Appl Sci 12:1298).
- Indicateurs collectifs : centroïde, largeur, profondeur, surface (enveloppe convexe), indice
  d'étirement (Frencken & Lemmink 2008 ; revues systématiques sur les variables collectives).
- Règles World Aquatics 2025 : possession 28 s, 18 s après exclusion ou rebond, exclusion 18 s,
  terrain de 25 m pour les deux sexes.

Toutes les classifications sont des estimations à partir du suivi vidéo (précision ~0,3-1 m) :
chaque résultat porte une couverture (part du temps analysable) et une confiance.
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from html import escape as _esc
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import ConvexHull, QhullError

# ----------------------------------------------------------------------------- paramètres
HZ = 5.0                       # fréquence d'analyse (images/s)
SET_MIN_PLAYERS = 4            # attaque placée : au moins 4 attaquantes dans la moitié offensive
MARK_TIGHT_M = 1.8             # marquage serré (pressing), marge incluse pour le bruit du suivi
MARK_LOOSE_M = 3.0             # au-delà : attaquante laissée libre (zone / lâcher)
CF_ZONE = (1.0, 4.0, 2.5)      # avant-centre : 1 à 4 m de la ligne de but, |y| < 2,5 m
TRANSITION_WINDOW_S = 7.0      # après un changement de possession
COUNTER_SPEED_MS = 1.0         # vitesse du centroïde vers le but adverse

# gabarits de formation : (d = distance à la ligne de but, y = latéral, + = droite vue de l'attaque)
FORMATIONS = {
    "3-3": {"avant-centre": (2.0, 0.0), "ailière gauche": (2.5, -4.5), "ailière droite": (2.5, 4.5),
            "demi gauche": (5.5, -3.0), "demi droit": (5.5, 3.0), "arrière": (7.0, 0.0)},
    "arc (parapluie)": {"avant-centre": (2.0, 0.0), "ailière gauche": (3.0, -5.5), "ailière droite": (3.0, 5.5),
                        "demi gauche": (5.5, -4.0), "demi droit": (5.5, 4.0), "arrière": (7.0, 0.0)},
    "4-2": {"poteau gauche": (2.0, -1.6), "poteau droit": (2.0, 1.6), "aile gauche 5 m": (4.0, -5.5),
            "aile droite 5 m": (4.0, 5.5), "5 m gauche": (6.0, -2.0), "5 m droit": (6.0, 2.0)},
}
# rôles « 3-3 » utilisés pour l'attribution des postes (référence commune)
ROLE_TEMPLATE = FORMATIONS["3-3"]

SHOT_ZONES = [  # (nom, test(d, y)) - zones simples inspirées des aires de terrain des études de tirs
    ("2 m central", lambda d, y: d <= 3.0 and abs(y) <= 2.0),
    ("2-5 m gauche", lambda d, y: d <= 5.0 and y < -2.0),
    ("2-5 m droite", lambda d, y: d <= 5.0 and y > 2.0),
    ("5 m central", lambda d, y: 3.0 < d <= 6.0 and abs(y) <= 2.0),
    ("extérieur gauche", lambda d, y: d > 5.0 and y < -2.0),
    ("extérieur droit", lambda d, y: d > 5.0 and y > 2.0),
    ("extérieur central", lambda d, y: d > 6.0 and abs(y) <= 2.0),
]


@dataclass
class Frame:
    t: float
    pos: dict = field(default_factory=dict)        # id -> (x, y)


# ----------------------------------------------------------------------------- lecture
def _read_semicolon(path):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def load_results(out_dir):
    out = Path(out_dir)
    summary = json.loads((out / "resume.json").read_text(encoding="utf-8")) if (out / "resume.json").exists() else {}
    players = {}
    for r in _read_semicolon(out / "joueuses.csv"):
        players[int(r["id"])] = {"label": r["joueuse"], "team": r["equipe"],
                                 "gk": r["joueuse"].startswith("G"), "number": r.get("numero") or None}
    frames = {}
    with open(out / "trajectoires.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            t = float(r["t_s"])
            k = round(t * HZ)
            fr = frames.setdefault(k, Frame(k / HZ))
            fr.pos[int(r["id"])] = (float(r["x_m"]), float(r["y_m"]))
            if int(r["id"]) not in players:
                players[int(r["id"])] = {"label": r["joueuse"], "team": r["equipe"], "gk": r["joueuse"].startswith("G"),
                                         "number": None}
    ball = {}
    if (out / "ballon.csv").exists():
        with open(out / "ballon.csv", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                k = round(float(r["t_s"]) * HZ)
                holder = r.get("porteuse") or ""
                x = float(r["x_m"]) if r.get("x_m") else math.nan
                y = float(r["y_m"]) if r.get("y_m") else math.nan
                ball[k] = (x, y, holder)
    events = _read_semicolon(out / "evenements.csv")
    return summary, players, [frames[k] for k in sorted(frames)], ball, events


# ----------------------------------------------------------------------------- géométrie
class Pool:
    def __init__(self, length=25.0, width=20.0, goal_width=3.0):
        self.L, self.W, self.gw = length, width, goal_width

    def goal(self, side):          # side 0 = but de gauche (x=0), 1 = but de droite (x=L)
        return np.array([0.0 if side == 0 else self.L, self.W / 2])

    def to_goal_frame(self, xy, side):
        """(d, y) : d = distance à la ligne de but, y latéral (+ = droite vue de l'attaquante face au but)."""
        xy = np.asarray(xy, float)
        if side == 0:
            return np.column_stack([xy[..., 0], xy[..., 1] - self.W / 2]) if xy.ndim == 2 else np.array([xy[0], xy[1] - self.W / 2])
        if xy.ndim == 2:
            return np.column_stack([self.L - xy[:, 0], self.W / 2 - xy[:, 1]])
        return np.array([self.L - xy[0], self.W / 2 - xy[1]])


def _hull_area(pts):
    if len(pts) < 3:
        return 0.0
    try:
        return float(ConvexHull(pts).volume)
    except QhullError:
        return 0.0


def team_shape(pts):
    """Indicateurs collectifs (Frencken & Lemmink) : centroïde, profondeur, largeur, surface, étirement."""
    pts = np.asarray(pts, float)
    if len(pts) == 0:
        return None
    c = pts.mean(0)
    return {"centroide": c.round(2).tolist(),
            "profondeur_m": round(float(np.ptp(pts[:, 0])), 2),
            "largeur_m": round(float(np.ptp(pts[:, 1])), 2),
            "surface_m2": round(_hull_area(pts), 1),
            "etirement_m": round(float(np.linalg.norm(pts - c, axis=1).mean()), 2)}


def voronoi_control(att, deff, box_depth=8.0, box_half_width=7.5, step=0.25):
    """Part de l'espace (rectangle 15 m x 8 m devant le but) la plus proche d'une attaquante
    plutôt que d'une défenseuse/gardienne. Coordonnées dans le repère du but (d, y)."""
    if len(att) == 0 or len(deff) == 0:
        return None
    ds = np.arange(step / 2, box_depth, step)
    ys = np.arange(-box_half_width + step / 2, box_half_width, step)
    G = np.stack(np.meshgrid(ds, ys, indexing="ij"), -1).reshape(-1, 2)
    da = np.min(np.linalg.norm(G[:, None, :] - np.asarray(att)[None], axis=2), axis=1)
    dd = np.min(np.linalg.norm(G[:, None, :] - np.asarray(deff)[None], axis=2), axis=1)
    cell = step * step
    return {"attaque_m2": round(float((da < dd).sum() * cell), 1), "defense_m2": round(float((dd <= da).sum() * cell), 1)}


# ----------------------------------------------------------------------------- formations / défense
def classify_formation(att_dy, templates=FORMATIONS):
    """Gabarit le plus proche (affectation hongroise, décalage latéral libre). Retourne
    (nom, coût moyen m, rôles {index: rôle}, marge de confiance m)."""
    A = np.asarray(att_dy, float)
    scores = []
    for name, tpl in templates.items():
        roles = list(tpl)
        T = np.array([tpl[r] for r in roles])
        if len(A) > len(T):
            continue
        best = None
        for shift in np.linspace(-2.0, 2.0, 9):
            Ts = T + [0, shift]
            C = np.linalg.norm(A[:, None, :] - Ts[None], axis=2)
            r, c = linear_sum_assignment(C)
            cost = C[r, c].mean()
            if best is None or cost < best[0]:
                best = (cost, {int(i): roles[j] for i, j in zip(r, c)})
        scores.append((best[0], name, best[1]))
    scores.sort(key=lambda s: s[0])
    if not scores:
        return None, math.nan, {}, 0.0
    margin = scores[1][0] - scores[0][0] if len(scores) > 1 else 0.0
    return scores[0][1], float(scores[0][0]), scores[0][2], float(margin)


def classify_defense(att_dy, def_dy, man_down=False):
    """Système défensif sur une image d'attaque placée. Coordonnées dans le repère du but défendu.
    Retourne (système, indicateurs)."""
    A, D = np.asarray(att_dy, float), np.asarray(def_dy, float)
    if len(A) < 3 or len(D) < 3:
        return None, {}
    C = np.linalg.norm(A[:, None, :] - D[None], axis=2)
    r, c = linear_sum_assignment(C)
    mark = np.full(len(A), np.inf)
    mark[r] = C[r, c]
    goal_side = np.zeros(len(A), bool)
    for i, j in zip(r, c):
        goal_side[i] = D[j, 0] <= A[i, 0] + 0.3
    # avant-centre : attaquante la plus proche du but dans le couloir central
    cf_cand = [i for i in range(len(A)) if CF_ZONE[0] <= A[i, 0] <= CF_ZONE[1] and abs(A[i, 1]) <= CF_ZONE[2]]
    cf = min(cf_cand, key=lambda i: A[i, 0]) if cf_cand else None
    near_cf = []
    if cf is not None:
        near_cf = [j for j in range(len(D)) if np.linalg.norm(D[j] - A[cf]) <= 2.2]
    perim = [i for i in range(len(A)) if i != cf]
    free_perim = [i for i in perim if mark[i] > MARK_LOOSE_M]
    tight = int((mark <= MARK_TIGHT_M).sum())
    dist_goal = np.linalg.norm(D - [0, 0], axis=1)
    feats = {"marquage_moyen_m": round(float(np.mean(np.minimum(mark, 8))), 2),
             "attaquantes_serrees": tight, "perimetre_libre": len(free_perim),
             "defense_cote_but_pct": round(100 * float(goal_side.mean()), 0),
             "defenseuses_a_5m_pct": round(100 * float((dist_goal <= 5.5).mean()), 0),
             "aide_sur_pointe": len(near_cf)}
    if man_down:
        compact = float(np.median(dist_goal))
        system = "infériorité : zone en boîte (resserrée)" if compact <= 4.5 else "infériorité : zone anticipation (sorties)"
        feats["distance_mediane_but_m"] = round(compact, 2)
        return system, feats
    compact = float(np.median(dist_goal))
    feats["distance_mediane_but_m"] = round(compact, 2)
    if cf is not None and len(near_cf) >= 2 and free_perim:
        ys = sorted(D[j, 1] - A[cf, 1] for j in near_cf)
        ds = [D[j, 0] - A[cf, 0] for j in near_cf]
        if ys[0] < -0.5 and ys[-1] > 0.5 and max(abs(x) for x in ds) < 1.5:
            system = "zone Brescia (deux défenseuses de part et d'autre de la pointe)"
        elif len(free_perim) >= 3 or compact <= 4.0:
            system = "zone compacte (repli autour de la pointe)"
        else:
            system = "zone M / lâcher sur la pointe"
    elif len(free_perim) >= 2:
        system = "zone (attaquantes extérieures laissées)"
    elif tight >= max(4, len(A) - 1):
        system = "pressing (homme à homme serré)"
    else:
        system = "zone-pressing (mixte)"
    return system, feats


# ----------------------------------------------------------------------------- analyse principale
def smooth_frames(frames, half_window=3):
    """Moyenne glissante centrée (±0,6 s à 5 Hz) par joueuse : les formations évoluent lentement,
    le bruit du suivi est atténué sans effacer les déplacements tactiques."""
    by_pid = defaultdict(list)
    for i, fr in enumerate(frames):
        for pid, xy in fr.pos.items():
            by_pid[pid].append((i, xy))
    for pid, seq in by_pid.items():
        idx = np.array([i for i, _ in seq]); P = np.array([xy for _, xy in seq], float)
        for n, i in enumerate(idx):
            m = (np.abs(idx - i) <= half_window)
            frames[i].pos[pid] = tuple(P[m].mean(0))
    return frames


def _halftime(summary, frames, players, teams, length, min_part_s=60.0):
    """(instant de changement de côté en s de vidéo ou None, origine). P1-195.

    1) réglage « mi_temps_s » du suivi (resume.json), s'il tombe dans le segment ;
    2) sinon, changement de côté net et durable des gardiennes : pour chaque équipe dont la gardienne est
       suivie, meilleure coupure en deux parties d'au moins `min_part_s` ; retenue seulement si le côté est
       stable à ≥ 90 % de part et d'autre et qu'un côté constant expliquerait < 75 % des images, et si les
       équipes concordent (à 60 s près). Jamais deviné au-delà."""
    if not frames:
        return None, None
    t0, t1 = frames[0].t, frames[-1].t
    ht = summary.get("mi_temps_s") if isinstance(summary, dict) else None
    try:
        ht = float(ht) if ht not in (None, "") else None
    except (TypeError, ValueError):
        ht = None
    if ht is not None:
        return (ht, "réglage du suivi") if t0 < ht <= t1 else (None, None)
    found = []
    for tm in teams:
        pts = [(fr.t, xy[0] < length / 2) for fr in frames for pid, xy in fr.pos.items()
               if players.get(pid, {}).get("team") == tm and players[pid]["gk"]]
        if len(pts) < 20:
            continue
        ts = np.array([p[0] for p in pts])
        left = np.array([p[1] for p in pts], float)
        order = np.argsort(ts, kind="stable")
        ts, left = ts[order], left[order]
        n = len(ts)
        const = max(left.mean(), 1 - left.mean())
        if const >= 0.75:
            continue
        cl = np.cumsum(left)
        best = None
        for i in range(1, n):
            if ts[i] - ts[0] < min_part_s or ts[-1] - ts[i] < min_part_s:
                continue
            a = cl[i - 1] / i                         # part « gauche » avant la coupure
            b = (cl[-1] - cl[i - 1]) / (n - i)        # après
            agree = min(max(a, 1 - a), max(b, 1 - b))
            if (a >= 0.5) != (b >= 0.5) and (best is None or agree > best[0]):
                best = (agree, float(ts[i]))
        if best and best[0] >= 0.9:
            found.append(best[1])
    if found and max(found) - min(found) <= 60.0:
        return float(np.median(found)), "changement de côté des gardiennes"
    return None, None


def analyze(out_dir, length=25.0, width=20.0, team_names=None, log=lambda *a: None, smooth=True):
    summary, players, frames, ball, events = load_results(out_dir)
    if smooth:
        frames = smooth_frames(frames)
    pool = Pool(length, width)
    if not frames:
        return {"erreur": "aucune trajectoire"}
    teams = sorted({p["team"] for p in players.values()})
    if team_names:
        teams = [t for t in team_names if t in teams] + [t for t in teams if t not in team_names]
    label = {pid: p["label"] for pid, p in players.items()}

    # but défendu par chaque équipe : position médiane des gardiennes (sinon des joueuses en défense).
    # P1-195 : les équipes changent de but à la mi-temps. Instant donné par le réglage (resume.json
    # « mi_temps_s ») ou, à défaut, changement de côté net et durable des gardiennes ; positions de la
    # 2e mi-temps ramenées dans le sens de la 1re pour estimer le but défendu au début.
    ht, ht_source = _halftime(summary, frames, players, teams, length)
    defended = {}
    for tm in teams:
        gx = [(xy[0] if ht is None or fr.t < ht else length - xy[0]) for fr in frames for pid, xy in fr.pos.items()
              if players.get(pid, {}).get("team") == tm and players[pid]["gk"]]
        if gx:
            defended[tm] = 0 if np.median(gx) < length / 2 else 1
    if len(defended) == 1:
        (tm, s), = defended.items()
        for o in teams:
            if o != tm:
                defended[o] = 1 - s
    for i, tm in enumerate(teams):
        defended.setdefault(tm, i % 2)
    defended_2 = {tm: 1 - s for tm, s in defended.items()}

    def defended_at(t):
        return defended_2 if ht is not None and t is not None and t >= ht else defended
    log(f"buts défendus : {defended}" + (f" puis {defended_2} après {ht:.0f} s ({ht_source})" if ht is not None else ""))

    holder_team = {}
    for k, (_, _, h) in ball.items():
        if h:
            for pid, lab in label.items():
                if lab == h:
                    holder_team[k] = players[pid]["team"]
                    break

    per_frame = []
    prev_team, change_t = None, -1e9
    prev_centroid = {}
    cen_hist = defaultdict(list)          # équipe -> [(t, x centroïde)] pour la règle de mouvement
    imb_hist = []                         # [(t, écart attaquantes - défenseuses dans la moitié)]
    for fr in frames:
        k = round(fr.t * HZ)
        dfd = defended_at(fr.t)
        field_pl = {tm: [(pid, np.array(xy)) for pid, xy in fr.pos.items()
                         if players.get(pid, {}).get("team") == tm and not players[pid]["gk"]] for tm in teams}
        gks = {tm: [np.array(xy) for pid, xy in fr.pos.items()
                    if players.get(pid, {}).get("team") == tm and players[pid]["gk"]] for tm in teams}
        # moitié où se joue l'action : celle qui contient le plus de joueuses
        allx = [xy[0] for tm in teams for _, xy in field_pl[tm]]
        if len(allx) < 6:
            per_frame.append(None)
            continue
        side = 0 if np.median(allx) < length / 2 else 1
        # possession : 1) ballon si connu ; 2) transition : quand les deux équipes nagent vite dans le
        # même sens, celle qui va vers le but qu'elle attaque a le ballon (l'autre se replie) ;
        # 3) attaque placée : l'équipe la plus proche du but est en défense.
        att_team = holder_team.get(k)
        vx = {}
        for tm in teams:
            if field_pl[tm]:
                cx = float(np.mean([xy[0] for _, xy in field_pl[tm]]))
                h_ = cen_hist[tm]
                h_.append((fr.t, cx))
                while h_ and fr.t - h_[0][0] > 1.0:
                    h_.pop(0)
                if len(h_) >= 3 and h_[-1][0] - h_[0][0] > 0.3:
                    vx[tm] = (h_[-1][1] - h_[0][1]) / (h_[-1][0] - h_[0][0])
        if att_team is None and len(vx) == 2 and len(teams) == 2:
            v1, v2 = (vx[t] for t in teams)
            if abs(v1) > 0.8 and abs(v2) > 0.8 and v1 * v2 > 0:
                direction = 1 if v1 > 0 else 0          # but vers lequel on nage (1 = droite)
                movers = [t for t in teams if (1 - dfd[t]) == direction]
                if movers:
                    att_team = movers[0]
        geo = None
        if len(teams) == 2:
            dmean = {}
            for tm in teams:
                dd = [pool.to_goal_frame(xy, side)[0] for _, xy in field_pl[tm]]
                dd = [d for d in dd if d <= length / 2] or dd
                dmean[tm] = float(np.median(dd)) if dd else 99.0
            defending_geo = min(dmean, key=dmean.get)
            geo = [t for t in teams if t != defending_geo][0]
            # cohérence : l'équipe qui défend ce but doit être celle qui le défend réellement
            if dfd.get(defending_geo) != side:
                geo = None
        if att_team is None:
            att_team = geo if geo is not None else (prev_team if fr.t - change_t < 30 and prev_team else None)
        if att_team is None:
            per_frame.append(None)
            continue
        def_team = [t for t in teams if t != att_team][0] if len(teams) == 2 else None
        target = 1 - dfd[att_team]                        # but attaqué
        if att_team != prev_team:
            prev_team, change_t = att_team, fr.t
        A = [(pid, pool.to_goal_frame(xy, target)) for pid, xy in field_pl[att_team]]
        D = [(pid, pool.to_goal_frame(xy, target)) for pid, xy in field_pl.get(def_team, [])]
        Dg = [pool.to_goal_frame(xy, target) for xy in gks.get(def_team, [])]
        n_att_half = sum(1 for _, a in A if a[0] <= length / 2)
        n_def_half = sum(1 for _, d in D if d[0] <= length / 2)
        cen = np.mean([a for _, a in A], axis=0) if A else None
        v_goal = None
        if cen is not None and att_team in prev_centroid:
            pc, pt = prev_centroid[att_team]
            if fr.t - pt > 0:
                v_goal = (pc[0] - cen[0]) / (fr.t - pt)       # >0 : vers le but adverse
        if cen is not None:
            prev_centroid[att_team] = (cen, fr.t)
        # situation de jeu (Lupo et al. 2012)
        since = fr.t - change_t
        if since <= TRANSITION_WINDOW_S and n_att_half < SET_MIN_PLAYERS:
            ball_d = None
            if k in ball and math.isfinite(ball[k][0]):
                ball_d = pool.to_goal_frame(ball[k][:2], target)[0]
            front = ball_d if ball_d is not None else (min(a[0] for _, a in A) if A else 99)
            ahead_att = sum(1 for _, a in A if a[0] <= front + 0.5)
            ahead_def = sum(1 for _, d in D if d[0] <= front + 0.5)
            situation = "contre-attaque" if (ahead_att > ahead_def and (v_goal or 0) > COUNTER_SPEED_MS) else "transition"
        elif n_att_half >= SET_MIN_PLAYERS:
            # supériorité numérique : écart persistant >= 3 s, hors fin de contre-attaque (défenseuses en retard)
            imb_hist.append((fr.t, n_att_half - n_def_half, att_team))
            while imb_hist and fr.t - imb_hist[0][0] > 3.0:
                imb_hist.pop(0)
            sustained = len(imb_hist) >= int(2.5 * HZ) and all(d >= 1 and a == att_team for _, d, a in imb_hist)
            if sustained and since > 4.0 and n_att_half >= 6 and n_def_half <= 5:
                situation = "supériorité (6c5)"
            else:
                situation = "attaque placée"
        else:
            situation = "transition"
        bd = None
        if k in ball and math.isfinite(ball[k][0]) and 0 <= ball[k][0] <= length and 0 <= ball[k][1] <= width:
            bd = pool.to_goal_frame(ball[k][:2], target)
        per_frame.append({"t": fr.t, "att": att_team, "def": def_team, "situation": situation, "A": A, "D": D, "ball_dy": bd,
                          "Dg": Dg, "target": target, "v_goal": v_goal, "since": since})
    res = _aggregate(per_frame, players, teams, pool, events, summary, defended_at, log)
    res["mi_temps_s"] = round(ht, 1) if ht is not None else None
    res["mi_temps_source"] = ht_source
    if ht is not None:
        res["buts_defendus_2e_mi_temps"] = defended_2
    acts = _action_coords(events, players, frames, defended_at)
    for tm, lst in acts.items():
        zc = Counter()
        for a in lst:
            if a["type"] == "tir":
                d, yy = pool.to_goal_frame(a["from"], a["goal"])
                zc[next((n for n, test in SHOT_ZONES if test(d, yy)), "hors zones")] += 1
        if tm in res.get("actions", {}) and zc:
            res["actions"][tm]["zones_tir"] = dict(zc.most_common())
    res["_viz"] = {"times": [fr.t for fr in frames], "pos": [fr.pos for fr in frames], "ball": ball, "players": players,
                   "teams": teams, "L": length, "W": width, "valid": [p for p in per_frame if p], "actions": acts}
    return res


def _action_coords(events, players, frames, defended_at):
    """Positions des actions : passeuse au départ et réceptrice à l'arrivée, tireuse au départ du tir."""
    times = np.array([fr.t for fr in frames])
    lab2pid = {p["label"]: pid for pid, p in players.items()}

    def at(label, t):
        pid = lab2pid.get(label)
        if pid is None or not len(times):
            return None
        i = int(np.argmin(np.abs(times - t)))
        for j in sorted(range(max(0, i - 5), min(len(frames), i + 6)), key=lambda j: abs(j - i)):
            if pid in frames[j].pos:
                return frames[j].pos[pid]
        return None
    out = defaultdict(list)
    for e in events:
        typ, de, vers = e.get("type", ""), e.get("de") or "", e.get("vers") or ""
        try:
            t0 = float(e.get("t_debut_s") or 0); t1 = t0 + float(e.get("duree_s") or 0)
        except ValueError:
            continue
        pid = lab2pid.get(de)
        if pid is None:
            continue
        tm = players[pid]["team"]
        a = at(de, t0)
        if a is None:
            continue
        item = {"type": typ, "from": [float(a[0]), float(a[1])], "t": t0}
        if typ == "passe" and vers:
            b = at(vers, t1)
            if b is not None:
                item["to"] = [float(b[0]), float(b[1])]
        if typ == "tir":
            item["goal"] = 1 - defended_at(t0).get(tm, 0)
        out[tm].append(item)
    return dict(out)


def _aggregate(per_frame, players, teams, pool, events, summary, defended_at, log):
    defended = defended_at(None)
    valid = [p for p in per_frame if p]
    total = len(per_frame)
    out = {"methode": __doc__.split("\n\n")[0], "frequence_hz": HZ, "images_analysees": len(valid),
           "couverture_pct": round(100 * len(valid) / max(1, total), 1), "buts_defendus": defended, "equipes": {}}
    label = {pid: p["label"] for pid, p in players.items()}
    for tm in teams:
        att = [p for p in valid if p["att"] == tm]
        dfn = [p for p in valid if p["def"] == tm]
        sit = Counter(p["situation"] for p in att)
        res = {"possession_estimee_pct": round(100 * len(att) / max(1, len(valid)), 1),
               "situations_attaque_pct": {k: round(100 * v / max(1, len(att)), 1) for k, v in sit.most_common()}}
        # --- formations offensives (attaque placée et supériorité)
        form_counts, form_conf, roles_time = Counter(), [], defaultdict(Counter)
        role_pos = defaultdict(list)          # poste -> positions (d, y) mesurées
        shapes, vor = [], []
        for p in att:
            if p["situation"] not in ("attaque placée", "supériorité (6c5)"):
                continue
            Aset = [(pid, a) for pid, a in p["A"] if a[0] <= 12]
            if len(Aset) < 5:
                continue
            pts = np.array([a for _, a in Aset])
            tpl = FORMATIONS if p["situation"] == "supériorité (6c5)" else {k: v for k, v in FORMATIONS.items()}
            name, cost, roles, margin = classify_formation(pts, tpl)
            if name is None:
                continue
            if cost > 2.5:
                name = "non structurée / mouvement"
            p["formation"] = name
            form_counts[(p["situation"], name)] += 1
            form_conf.append(margin)
            _, _, rroles, _ = classify_formation(pts, {"3-3": ROLE_TEMPLATE})
            p["roles"] = {rroles[i]: a for i, (pid, a) in enumerate(Aset) if i in rroles}
            for i, (pid, a) in enumerate(Aset):
                if i in rroles:
                    roles_time[pid][rroles[i]] += 1
                    if p["situation"] == "attaque placée":
                        role_pos[rroles[i]].append(a)
            shapes.append(team_shape(pts))
            v = voronoi_control(pts, np.array([d for _, d in p["D"]] + list(p["Dg"])) if p["D"] else np.zeros((0, 2)))
            if v:
                vor.append(v)
        res["formations_offensives"] = [
            {"situation": s, "formation": f, "part_pct": round(100 * c / max(1, sum(form_counts.values())), 1)}
            for (s, f), c in form_counts.most_common()]
        res["formations_offensives_duree_s"] = round(sum(form_counts.values()) / HZ, 1)
        res["formation_confiance_m"] = round(float(np.median(form_conf)), 2) if form_conf else None
        if shapes:
            res["forme_attaque_placee"] = {k: round(float(np.mean([s[k] for s in shapes])), 2)
                                           for k in ("profondeur_m", "largeur_m", "surface_m2", "etirement_m")}
        if vor:
            a = np.array([v["attaque_m2"] for v in vor]); d = np.array([v["defense_m2"] for v in vor])
            res["controle_espace_devant_but"] = {"attaque_m2": round(float(a.mean()), 1), "defense_m2": round(float(d.mean()), 1),
                                                 "part_attaque_pct": round(100 * float(a.sum() / (a.sum() + d.sum())), 1)}
        res["positions_moyennes_postes"] = {r: np.mean(v, axis=0).round(2).tolist() for r, v in role_pos.items() if len(v) >= 5}
        res["postes_offensifs"] = []
        for pid, cnt in sorted(roles_time.items(), key=lambda kv: -sum(kv[1].values())):
            tot = sum(cnt.values())
            if tot < 5:
                continue
            main, n = cnt.most_common(1)[0]
            res["postes_offensifs"].append({"joueuse": label.get(pid, str(pid)), "poste_principal": main,
                                            "part_pct": round(100 * n / tot, 0),
                                            "repartition": {r: round(100 * v / tot, 0) for r, v in cnt.most_common()}})
        # --- systèmes défensifs (quand l'adversaire attaque)
        dcount, feats_acc = Counter(), defaultdict(list)
        cf_markers = Counter()
        for p in dfn:
            if p["situation"] not in ("attaque placée", "supériorité (6c5)"):
                continue
            Aset = [a for _, a in p["A"] if a[0] <= 12]
            Dset = [d for _, d in p["D"] if d[0] <= 12]
            sysname, f = classify_defense(Aset, Dset, man_down=p["situation"] == "supériorité (6c5)")
            if sysname is None:
                continue
            dcount[sysname] += 1
            p["defense"] = sysname
            for k, v in f.items():
                feats_acc[k].append(v)
            # qui défend sur l'avant-centre
            cf = [a for a in p["A"] if CF_ZONE[0] <= a[1][0] <= CF_ZONE[1] and abs(a[1][1]) <= CF_ZONE[2]]
            if cf:
                cfp = min(cf, key=lambda a: a[1][0])[1]
                dd = sorted(p["D"], key=lambda d: np.linalg.norm(d[1] - cfp))
                if dd and np.linalg.norm(dd[0][1] - cfp) < 2.0:
                    cf_markers[dd[0][0]] += 1
        tot = sum(dcount.values())
        res["systemes_defensifs"] = [{"systeme": k, "part_pct": round(100 * v / max(1, tot), 1)} for k, v in dcount.most_common()]
        res["systemes_defensifs_duree_s"] = round(tot / HZ, 1)   # P1-220 : taille de l'échantillon
        res["indicateurs_defense"] = {k: round(float(np.mean(v)), 2) for k, v in feats_acc.items()}
        res["defense_sur_pointe"] = [{"joueuse": label.get(pid, str(pid)), "part_pct": round(100 * n / max(1, sum(cf_markers.values())), 0)}
                                     for pid, n in cf_markers.most_common(3)]
        # --- transitions : vitesse et supériorité numérique à l'arrivée
        speeds = [p["v_goal"] for p in att if p["situation"] in ("contre-attaque", "transition") and p["v_goal"] is not None
                  and p["since"] <= 5]
        res["transition"] = {"vitesse_moyenne_vers_but_ms": round(float(np.mean(speeds)), 2) if speeds else None,
                             "part_contre_attaque_pct": res["situations_attaque_pct"].get("contre-attaque", 0.0)}
        out["equipes"][tm] = res
    out["chronologie"] = _timeline(valid)
    out["actions"] = _action_tendencies(events, players, pool, defended_at)
    out["observations"] = _observations(out)
    out["qualite_suivi"] = {"calibration": summary.get("calibration"), "ballon_detecte_pct": summary.get("ballon_detecte_pct"),
                            "avertissement": "Classifications estimées à partir du suivi vidéo ; à confirmer à la vidéo pour les décisions de match."}
    return out


def _smooth(labels, win):
    """Vote majoritaire glissant (supprime les bascules d'une image dues au bruit du suivi)."""
    out = []
    for i in range(len(labels)):
        w = [l for l in labels[max(0, i - win):i + win + 1] if l is not None]
        out.append(Counter(w).most_common(1)[0][0] if w else None)
    return out


def _timeline(valid, min_s=2.0):
    """Séquences homogènes : équipe en attaque, situation, formation, défense adverse."""
    if not valid:
        return []
    win = int(HZ)                        # ± 1 s
    sits = _smooth([(p["att"], p["situation"]) for p in valid], win // 2)
    setp = ("attaque placée", "supériorité (6c5)")
    fo = _smooth([p.get("formation") for p in valid], win)
    de = _smooth([p.get("defense") for p in valid], win)
    keys = [(a, sit, f if sit in setp else None, d if sit in setp else None) for (a, sit), f, d in zip(sits, fo, de)]
    segs, start = [], 0
    for i in range(1, len(valid) + 1):
        if i == len(valid) or keys[i] != keys[start] or valid[i]["t"] - valid[i - 1]["t"] > 1.5:
            t0, t1 = valid[start]["t"], valid[i - 1]["t"] + 1 / HZ
            if t1 - t0 >= min_s:
                a, sit, f, d = keys[start]
                segs.append({"debut_s": round(t0, 1), "fin_s": round(t1, 1), "attaque": a, "situation": sit,
                             "formation": f, "defense_adverse": d})
            start = i
    return segs


def _action_tendencies(events, players, pool, defended_at):
    by_team = defaultdict(lambda: {"passes": 0, "tirs": 0, "pertes": 0, "zones_tir": Counter(), "reseau_passes": Counter()})
    lab2team = {p["label"]: p["team"] for p in players.values()}
    for e in events:
        typ = e.get("type", "")
        de, vers = e.get("de") or "", e.get("vers") or ""
        tm = lab2team.get(de) or e.get("equipe") or None
        if not tm:
            continue
        b = by_team[tm]
        if typ == "passe":
            b["passes"] += 1
            if vers:
                b["reseau_passes"][f"{de} → {vers}"] += 1
        elif typ == "tir":
            b["tirs"] += 1
            try:
                # P1-220 : 0,0 m est une coordonnée valide (pas « absente ») — `or` prenait alors le point de départ.
                x = float(e["x_m"] if e.get("x_m") is not None else e.get("x_depart_m"))
                y = float(e["y_m"] if e.get("y_m") is not None else e.get("y_depart_m"))
                try:
                    t_ev = float(e.get("t_debut_s"))
                except (TypeError, ValueError):
                    t_ev = None
                side = 1 - defended_at(t_ev).get(tm, 0)
                d, yy = pool.to_goal_frame((x, y), side)
                for name, test in SHOT_ZONES:
                    if test(d, yy):
                        b["zones_tir"][name] += 1
                        break
            except (TypeError, ValueError):
                pass
        elif typ.startswith("perte"):
            b["pertes"] += 1
    return {tm: {"passes": b["passes"], "tirs": b["tirs"], "pertes": b["pertes"],
                 "zones_tir": dict(b["zones_tir"].most_common()),
                 "liaisons_frequentes": [{"liaison": k, "n": v} for k, v in b["reseau_passes"].most_common(6)]}
            for tm, b in by_team.items()}


DOUBLED_CF_KEYS = ("Brescia", "lâcher", "compacte")
DOUBLED_CF_MIN_PCT = 30.0
# P1-220 : une tendance (« défend surtout », « attaque majoritairement ») n'est énoncée qu'au-delà de 30 s de jeu
# analysé ; avant, deux images classées suffisaient pour écrire « défend surtout en pressing (100 %) ».
OBS_MIN_SAMPLE_S = 30.0


def _sample_s(r, key):
    """Durée analysée (s) ; None pour un résultat ancien qui ne la notait pas (comportement inchangé)."""
    v = r.get(key)
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _observations(out):
    """Phrases de préparation de match, générées seulement au-delà de seuils de couverture."""
    obs = []
    for tm, r in out["equipes"].items():
        dsample = _sample_s(r, "systemes_defensifs_duree_s")
        if r["systemes_defensifs"] and dsample is not None and dsample < OBS_MIN_SAMPLE_S:
            obs.append(f"Défense de {tm} : seulement {dsample:.0f} s d'attaque placée adverse analysées "
                       f"(moins de {OBS_MIN_SAMPLE_S:.0f} s) — système défensif non conclu.")
        elif r["systemes_defensifs"]:
            top = r["systemes_defensifs"][0]
            if top["part_pct"] >= 40:
                obs.append(f"{tm} défend surtout en {top['systeme']} ({top['part_pct']:.0f} % du temps d'attaque placée adverse analysé, supériorités comprises).")
            # P1-217 : « souvent doublée » exige une part réelle (≥ 30 % des attaques placées adverses analysées) ; avant,
            # un système « Brescia / lâcher / compacte » en 2e position à 3 % suffisait, à côté d'un pressing à 97 %.
            doubled = sum(s["part_pct"] for s in r["systemes_defensifs"]
                          if any(k in s["systeme"] for k in DOUBLED_CF_KEYS))
            if doubled >= DOUBLED_CF_MIN_PCT:
                obs.append(f"Contre {tm} : l'avant-centre est doublée sur {doubled:.0f} % du temps d'attaque "
                           f"placée adverse analysé → les tirs extérieurs des demis et de l'arrière seront ouverts ; travailler les tirs "
                           f"à 6-7 m et les permutations rapides côté opposé.")
            ind = r.get("indicateurs_defense", {})
            if ind.get("perimetre_libre", 0) >= 1.5:
                obs.append(f"{tm} laisse en moyenne {ind['perimetre_libre']:.1f} attaquantes extérieures à plus de 3 m.")
        fsample = _sample_s(r, "formations_offensives_duree_s")
        if r["formations_offensives"] and fsample is not None and fsample < OBS_MIN_SAMPLE_S:
            obs.append(f"Attaque de {tm} : seulement {fsample:.0f} s d'attaque placée analysées "
                       f"(moins de {OBS_MIN_SAMPLE_S:.0f} s) — formation non conclue.")
        elif r["formations_offensives"]:
            f = r["formations_offensives"][0]
            obs.append(f"{tm} attaque majoritairement en {f['formation']} ({f['situation']}, {f['part_pct']:.0f} %).")
        ce = r.get("controle_espace_devant_but")
        if ce:
            obs.append(f"En attaque placée, {tm} contrôle {ce['part_attaque_pct']:.0f} % de l'espace devant le but adverse "
                       f"(référence : les attaques réussies contrôlent davantage d'espace que la défense, Hochstein et al. 2022).")
        tr = r.get("transition", {})
        if tr.get("part_contre_attaque_pct", 0) >= 10:
            obs.append(f"{tm} joue beaucoup en contre-attaque ({tr['part_contre_attaque_pct']:.0f} % du temps offensif) : "
                       f"soigner le repli (premier défenseur sur la ligne de passe longue).")
    if out.get("couverture_pct", 100) < 50:
        obs.append(f"Couverture limitée ({out['couverture_pct']:.0f} % du temps) : conclusions provisoires.")
    return obs


# ----------------------------------------------------------------------------- rapport
def _svg_formation(r, pool, title):
    """Positions moyennes MESURÉES par poste (repère du but attaqué, vue de dessus), gabarit 3-3 en pointillés."""
    W, H, s = 340, 230, 14.0
    def P(d, y):
        return 170 + y * s, 20 + d * s
    el = [f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_esc(str(title))}">',
          f'<rect x="0" y="0" width="{W}" height="{H}" fill="#e6f4f7"/>',
          f'<line x1="0" y1="{20 + 2 * s}" x2="{W}" y2="{20 + 2 * s}" stroke="#d33" stroke-dasharray="4 3"/>',
          f'<line x1="0" y1="{20 + 5 * s}" x2="{W}" y2="{20 + 5 * s}" stroke="#d9a400" stroke-dasharray="4 3"/>',
          f'<rect x="{170 - 1.5 * s}" y="12" width="{3 * s}" height="8" fill="#fff" stroke="#333"/>',
          f'<text x="6" y="{20 + 2 * s - 3}" font-size="10" fill="#a22">2 m</text>',
          f'<text x="6" y="{20 + 5 * s - 3}" font-size="10" fill="#8a6d00">5 m</text>']
    for role, (d, y) in ROLE_TEMPLATE.items():
        x, yy = P(d, y)
        el.append(f'<circle cx="{x:.0f}" cy="{yy:.0f}" r="9" fill="none" stroke="#7a8b99" stroke-dasharray="2 2"/>')
    for role, (d, y) in (r.get("positions_moyennes_postes") or {}).items():
        x, yy = P(d, y)
        el.append(f'<circle cx="{x:.0f}" cy="{yy:.0f}" r="9" fill="#0a6ebd" opacity=".9"/>')
        el.append(f'<text x="{x:.0f}" y="{yy + 22:.0f}" font-size="9" text-anchor="middle" fill="#123">{role} ({d:.1f} m)</text>')
    el.append("</svg>")
    return "".join(el)


def write_report(result, out_dir):
    from .tactics_viz import VIEWER_CSS, VIEWER_JS, build_maps, maps_html, sequences_html
    out = Path(out_dir)
    viz = result.pop("_viz", None)
    seq_html = map_html = ""
    if viz:
        try:
            maps = build_maps(viz, result)
            result["cartes"] = {tm: {"cote_attaques_pct": m["cote_pct"]} for tm, m in maps.items()}
            map_html = maps_html(maps)
            seq_html = sequences_html(result, viz)
        except Exception as e:  # noqa: BLE001 - les illustrations ne doivent pas bloquer le rapport
            map_html = f'<p class="muted">Cartographies non produites : {e}</p>'
    (out / "tactique.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    h = ['<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Analyse tactique</title>',
         '<style>body{font-family:system-ui,Segoe UI,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#14212e}'
         'h1{font-size:26px}h2{font-size:20px;margin-top:28px;border-bottom:2px solid #0a6ebd;padding-bottom:4px}'
         'table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border-top:1px solid #dde5ec;padding:6px;text-align:left;font-size:14px}'
         '.bar{background:#0a6ebd;height:10px;border-radius:4px}.muted{color:#5b6b7a;font-size:13px}'
         '.obs li{margin:6px 0}.card{background:#f6f9fb;border:1px solid #dde5ec;border-radius:10px;padding:12px 16px;margin:12px 0}' + VIEWER_CSS + '</style></head><body>',
         '<h1>Analyse tactique</h1>',
         f'<p class="muted">Analyse automatique à {result["frequence_hz"]:.0f} images/s · couverture {result["couverture_pct"]:.0f} % · '
         f'{result["qualite_suivi"]["avertissement"]}</p>']
    if result.get("mi_temps_s") is not None:
        h.append(f'<p class="muted">Changement de côté pris en compte à {result["mi_temps_s"]:.0f} s de vidéo '
                 f'({result.get("mi_temps_source") or "réglage"}) : la 2e mi-temps est analysée dans le bon sens.</p>')
    if result.get("observations"):
        h.append('<div class="card"><b>À retenir pour la préparation</b><ul class="obs">' +
                 "".join(f"<li>{_esc(str(o))}</li>" for o in result["observations"]) + "</ul></div>")
    if seq_html:
        h.append('<h2>Séquences parlantes en 3D</h2><p class="muted">Séquences choisies automatiquement pour illustrer chaque constat '
                 '(la plus longue séquence stable de chaque type). Reconstitution à partir des positions mesurées ; '
                 'traînées = 2 dernières secondes.</p>' + seq_html)
    if map_html:
        h.append('<h2>Cartographies : placement et actions</h2>' + map_html)
    for tm, r in result["equipes"].items():
        h.append(f'<h2>{_esc(str(tm))}</h2><p>Possession estimée : <b>{r["possession_estimee_pct"]:.0f} %</b></p>')
        h.append("<h3>Situations de jeu en attaque</h3><table>")
        for k, v in r["situations_attaque_pct"].items():
            h.append(f'<tr><td>{k}</td><td style="width:50%"><div class="bar" style="width:{v:.0f}%"></div></td><td>{v:.0f} %</td></tr>')
        h.append("</table>")
        if r["formations_offensives"]:
            h.append("<h3>Formations offensives</h3><table><tr><th>Situation</th><th>Formation</th><th>Part</th></tr>")
            for f in r["formations_offensives"]:
                h.append(f'<tr><td>{f["situation"]}</td><td>{f["formation"]}</td><td>{f["part_pct"]:.0f} %</td></tr>')
            h.append("</table>")
        if r.get("postes_offensifs"):
            h.append("<h3>Postes occupés en attaque placée</h3><table><tr><th>Joueuse</th><th>Poste principal</th><th>Part</th></tr>")
            for p in r["postes_offensifs"]:
                h.append(f'<tr><td>{_esc(str(p["joueuse"]))}</td><td>{p["poste_principal"]}</td><td>{p["part_pct"]:.0f} %</td></tr>')
            h.append("</table>" + _svg_formation(r, None, "Positions moyennes par poste en attaque placée") +
                     '<p class="muted">Points pleins : positions moyennes mesurées (distance à la ligne de but). Cercles pointillés : gabarit 3-3 de référence.</p>')
        if r["systemes_defensifs"]:
            dsec = _sample_s(r, "systemes_defensifs_duree_s")
            h.append("<h3>Systèmes défensifs</h3>" + (f'<p class="muted">Échantillon : {dsec:.0f} s d\'attaque placée adverse analysées.</p>'
                     if dsec is not None else "") + "<table><tr><th>Système</th><th>Part</th></tr>")
            for d in r["systemes_defensifs"]:
                h.append(f'<tr><td>{d["systeme"]}</td><td>{d["part_pct"]:.0f} %</td></tr>')
            h.append("</table>")
            ind = r.get("indicateurs_defense", {})
            if ind:
                names = {"marquage_moyen_m": ("distance de marquage", " m"), "attaquantes_serrees": ("attaquantes marquées à moins de 1,8 m", ""),
                         "perimetre_libre": ("extérieures laissées à plus de 3 m", ""), "defense_cote_but_pct": ("défenseuses côté but", " %"),
                         "defenseuses_a_5m_pct": ("défenseuses dans les 5,5 m", " %"), "aide_sur_pointe": ("défenseuses à moins de 2,2 m de la pointe", ""),
                         "distance_mediane_but_m": ("distance médiane au but", " m")}
                h.append('<p class="muted">Indicateurs moyens : ' + " · ".join(
                    f"{names.get(k, (k, ''))[0]} {v:.1f}{names.get(k, (k, ''))[1]}" for k, v in ind.items()) + "</p>")
        if r.get("defense_sur_pointe"):
            h.append("<p>Défense sur l'avant-centre : " + ", ".join(f'{_esc(str(d["joueuse"]))} ({d["part_pct"]:.0f} %)' for d in r["defense_sur_pointe"]) + "</p>")
        if r.get("forme_attaque_placee"):
            f = r["forme_attaque_placee"]
            h.append(f'<p class="muted">Forme en attaque placée : profondeur {f["profondeur_m"]} m · largeur {f["largeur_m"]} m · '
                     f'surface {f["surface_m2"]} m² · étirement {f["etirement_m"]} m</p>')
        ce = r.get("controle_espace_devant_but")
        if ce:
            h.append(f'<p>Contrôle de l\'espace devant le but adverse (15 × 8 m, Voronoï) : attaque {ce["attaque_m2"]} m² · '
                     f'défense {ce["defense_m2"]} m² (<b>{ce["part_attaque_pct"]:.0f} %</b> pour l\'attaque)</p>')
        a = result.get("actions", {}).get(tm)
        if a:
            h.append(f'<p>Actions détectées : {a["passes"]} passes · {a["tirs"]} tirs · {a["pertes"]} pertes</p>')
    if result.get("chronologie"):
        h.append("<h2>Chronologie tactique</h2><table><tr><th>Temps</th><th>Attaque</th><th>Situation</th><th>Formation</th><th>Défense adverse</th></tr>")
        for sg in result["chronologie"]:
            m0, s0 = divmod(int(sg["debut_s"]), 60); m1, s1 = divmod(int(sg["fin_s"]), 60)
            h.append(f'<tr><td>{m0}:{s0:02d}–{m1}:{s1:02d}</td><td>{_esc(str(sg["attaque"]))}</td><td>{sg["situation"]}</td>'
                     f'<td>{sg["formation"] or "–"}</td><td>{sg["defense_adverse"] or "–"}</td></tr>')
        h.append("</table>")
    h.append('<h2>Méthode et références</h2><p class="muted">Situations de jeu et arrangements : Lupo, Condello & Tessitore (2012), '
             'J Sports Sci Med 11:516. Systèmes défensifs pressing / zone / zone-pressing : J Sports Sci Med 14:84 ; zones M et Brescia : '
             'pratique des entraîneurs internationaux (CWPA 2025). Contrôle de l\'espace : Hochstein, Hohenstein & Hohmann (2022), '
             'Appl Sci 12:1298. Variables collectives : Frencken & Lemmink (2008). Tirs : Canossa et al. (2020), J Hum Kinet 72:203. '
             'Règles World Aquatics 2025 (possession 28 s / 18 s, exclusion 18 s, terrain 25 m).</p>'
             + (f'<script>{VIEWER_JS}</script>' if seq_html else '') + '</body></html>')
    (out / "rapport_tactique.html").write_text("".join(h), encoding="utf-8")
    return out / "rapport_tactique.html"


def run_on_results(out_dir, length=25.0, width=20.0, log=lambda *a: None):
    res = analyze(out_dir, length, width, log=log)
    if "erreur" not in res:
        write_report(res, out_dir)
    return res


if __name__ == "__main__":
    import sys
    r = run_on_results(sys.argv[1], *(float(x) for x in sys.argv[2:4]))
    print(json.dumps(r.get("observations", r), ensure_ascii=False, indent=1))
