"""R43 : effectif cohérent. En water-polo il y a au plus 7 joueuses par équipe dans l'eau (6 de champ + 1
gardienne), moins pendant une exclusion temporaire ou quand une joueuse sort du champ de la caméra.

Le suivi produit des dizaines de pistes courtes par équipe, dont certaines passent d'une joueuse à une autre
(saut de position) et d'autres suivent deux fois la même joueuse. Ici :
1. chaque piste est coupée là où la position saute plus vite qu'une nageuse ne peut aller ;
2. les doublons (même endroit, même moment qu'un morceau déjà placé) sont écartés ;
3. les morceaux sont rangés, du plus long au plus court, dans 6 « places » de champ + 1 place de gardienne
   par équipe : un morceau ne peut aller que dans une place libre à ce moment-là, joignable à la nage depuis
   la position précédente de la place et vers la suivante, et de même numéro si les deux sont connus ;
4. un morceau qui ne trouve aucune place (une 8e joueuse au même instant) est un fantôme : écarté.

Résultat : au plus 14 joueuses, avec à chaque instant au plus 7 positions par équipe.
"""
from __future__ import annotations

import numpy as np

FIELD_SLOTS = 6
SWIM_MAX = 2.5        # m/s : vitesse maximale crédible d'une nageuse (sprint ~2 m/s)
JUMP_TOL = 1.2        # m : imprécision de position tolérée en plus
DUP_DIST = 1.0        # m : deux morceaux à moins de 1 m au même moment suivent la même joueuse
GK_NUMBERS = (1, 13)  # la gardienne porte le 1 (titulaire) ou le 13 (remplaçante)


def _segments(traj, fps):
    """Indices des positions observées, coupés aux sauts impossibles."""
    idx = np.where(np.isfinite(traj[:, 0]))[0]
    if len(idx) == 0:
        return []
    cuts = [0]
    for k in range(1, len(idx)):
        dt = (idx[k] - idx[k - 1]) / fps
        d = float(np.hypot(*(traj[idx[k]] - traj[idx[k - 1]])))
        if d > JUMP_TOL + SWIM_MAX * dt:
            cuts.append(k)
    cuts.append(len(idx))
    return [idx[a:b] for a, b in zip(cuts[:-1], cuts[1:])]


def split_pieces(players, fps, numbers=None, min_obs=None):
    """Morceaux continus de chaque piste. Le numéro lu sur une piste va à son plus long morceau."""
    numbers = numbers or {}
    min_obs = min_obs if min_obs is not None else max(3, int(0.5 * fps))
    pieces = []
    for pid, p in players.items():
        tr = np.asarray(p["traj"], float)
        segs = _segments(tr, fps)
        if not segs:
            continue
        num = numbers.get(str(pid), p.get("number"))
        num = num if isinstance(num, int) else None
        longest = max(range(len(segs)), key=lambda i: len(segs[i]))
        for i, s in enumerate(segs):
            pnum = num if i == longest else None
            if len(s) < min_obs and pnum is None:
                continue
            gk = p.get("cls") == "GK" or (pnum in GK_NUMBERS)     # 1 ou 13 : c'est la gardienne
            if gk and pnum is not None and pnum not in GK_NUMBERS:
                pnum = None                                        # une gardienne ne porte que le 1 ou le 13
            pieces.append({"pid": pid, "team": p["team"], "gk": gk, "num": pnum,
                           "idx": s, "xy": tr[s], "pix": (np.asarray(p["pix"])[s] if p.get("pix") is not None else None),
                           "track_ids": list(p.get("track_ids", []))})
    return pieces


class _Slot:
    def __init__(self, n):
        self.occ = np.zeros(n, bool)
        self.xy = np.full((n, 2), np.nan)
        self.pix = None
        self.num = None
        self.track_ids = []
        self.pids = set()
        self.frames = []          # indices observés, triés
        self.pieces = []

    def _neighbours(self, a, b):
        f = np.asarray(self.frames)
        if len(f) == 0:
            return None, None
        k = np.searchsorted(f, a)
        before = int(f[k - 1]) if k > 0 else None
        k2 = np.searchsorted(f, b, side="right")
        after = int(f[k2]) if k2 < len(f) else None
        return before, after

    seg = None            # numéro de période de jeu par image (entre deux arrêts de jeu), voir stoppages()

    def cost(self, pc, fps):
        """Coût d'ajout du morceau (None = impossible). Deux numéros différents dans une même place = un
        remplacement : permis à tout moment (règlement : remplacements aussi en cours de jeu), seulement plus
        probable pendant un arrêt de jeu (habitude, pas une règle) : pénalité plus faible après un arrêt."""
        penalty = 0.0
        if pc["num"] is not None:
            other = [q for q in self.pieces if q["num"] is not None and q["num"] != pc["num"]]
            if other:
                s0 = self.seg[int(pc["idx"][0])] if self.seg is not None else 0
                same = self.seg is None or any(self.seg[int(q["idx"][0])] == s0 or self.seg[int(q["idx"][-1])] == s0
                                               for q in other)
                penalty = 8.0 if same else 3.0
        idx = pc["idx"]
        a, b = int(idx[0]), int(idx[-1])
        if self.occ[idx].any():
            return None
        before, after = self._neighbours(a, b)
        if before is None and after is None:
            return 8.0                              # place vide : à n'utiliser que faute de mieux
        c = 0.0
        for nb, f in ((before, a), (after, b)):
            if nb is None:
                continue
            dt = abs(f - nb) / fps
            p_xy = pc["xy"][0] if f == a else pc["xy"][-1]
            d = float(np.hypot(*(self.xy[nb] - p_xy)))
            if d > JUMP_TOL + SWIM_MAX * dt:
                return None
            c += d + 0.15 * min(dt, 20.0)
        if pc["num"] is not None and self.num == pc["num"]:
            c -= 5.0                                # même numéro lu : fortement préféré
        return c + penalty

    def add(self, pc):
        idx = pc["idx"]
        self.occ[idx] = True
        self.xy[idx] = pc["xy"]
        if pc["pix"] is not None:
            if self.pix is None:
                self.pix = np.full((len(self.occ), pc["pix"].shape[1]), np.nan)
            self.pix[idx] = pc["pix"]
        if pc["num"] is not None:
            self.num = pc["num"]
        self.track_ids += [t for t in pc["track_ids"] if t not in self.track_ids]
        self.pids.add(pc["pid"])
        self.frames = sorted(set(self.frames) | set(int(i) for i in idx))
        self.pieces.append(pc)

    def remove(self, pc):
        idx = pc["idx"]
        self.occ[idx] = False
        self.xy[idx] = np.nan
        if self.pix is not None:
            self.pix[idx] = np.nan
        self.pieces = [q for q in self.pieces if q is not pc]
        self.frames = sorted(set(self.frames) - set(int(i) for i in idx))
        nums = [q["num"] for q in self.pieces if q["num"] is not None]
        self.num = nums[-1] if nums else None
        self.pids = {q["pid"] for q in self.pieces}
        self.track_ids = [t for q in self.pieces for t in q["track_ids"]]


def _weakest_overlap(pc, slots, fps):
    """Morceau déjà placé, plus court que pc, qui le gêne seul dans sa place (pour l'échanger)."""
    idx = pc["idx"]
    best = None
    for s in slots:
        blocking = [q for q in s.pieces if s.occ[idx].any() and np.intersect1d(q["idx"], idx).size]
        if len(blocking) != 1 or blocking[0]["num"] is not None:
            continue
        q = blocking[0]
        if len(q["idx"]) < len(idx) and (best is None or len(q["idx"]) < len(best[1]["idx"])):
            best = (s, q)
    return best


def _duplicate(pc, slots):
    """Le morceau suit-il une joueuse déjà placée (même endroit au même moment) ?"""
    idx = pc["idx"]
    for s in slots:
        m = s.occ[idx]
        if m.sum() < 0.5 * len(idx):
            continue
        d = np.hypot(*(s.xy[idx[m]] - pc["xy"][m]).T)
        if np.median(d) < DUP_DIST:
            return True
    return False


def stoppages(players, fps, n, slow=0.35, min_s=4.0, with_still=False):
    """R47 : périodes de jeu. Un arrêt de jeu = au moins `min_s` secondes où les joueuses vues bougent à peine
    (vitesse médiane < `slow` m/s). Les remplacements se font aux arrêts : entre deux
    arrêts, une place de l'effectif garde la même joueuse. Renvoie un numéro de période par image."""
    sp = np.full((max(1, len(players)), n), np.nan)
    for i, p in enumerate(players.values()):
        tr = np.asarray(p["traj"], float)
        v = np.hypot(*np.diff(tr, axis=0).T) * fps
        sp[i, 1:] = v
    import warnings
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(sp, axis=0)
    w = max(1, int(round(2 * fps)))
    m = np.where(np.isfinite(med), med, slow + 1.0)    # personne de vu : inconnu, on suppose le jeu en cours
    sm = np.convolve(m, np.ones(w) / w, mode="same")
    still = sm < slow
    seg = np.zeros(n, int)
    k, run = 0, 0
    for f in range(n):
        run = run + 1 if still[f] else 0
        if run == int(min_s * fps):
            k += 1
        seg[f] = k
    if with_still:
        # images d'arrêt (au moins min_s s d'immobilité) : le chronomètre est arrêté, pas du temps de jeu
        stop = np.zeros(n, bool)
        f = 0
        while f < n:
            if still[f]:
                g = f
                while g < n and still[g]:
                    g += 1
                if g - f >= int(min_s * fps):
                    stop[f:g] = True
                f = g
            else:
                f += 1
        return seg, stop
    return seg


def _number_groups(slot, gk):
    """Place de l'effectif séparée par numéro lu. Un morceau non lu prend le numéro du morceau lu le plus proche
    dans le temps (même période de jeu d'abord), donc le numéro lu vaut aussi pour le suivi d'avant la lecture.
    Gardienne : 1 ou 13, le 1 si rien n'est lu."""
    key = "gnum" if gk else "num"
    valid = (lambda v: v in GK_NUMBERS) if gk else (lambda v: isinstance(v, int))
    seg = slot.seg
    pcs = sorted(slot.pieces, key=lambda q: int(q["idx"][0]))
    known = [(int(q["idx"][0]), int(q["idx"][-1]), q[key]) for q in pcs if valid(q.get(key))]
    by = {}
    for q in pcs:
        num = q[key] if valid(q.get(key)) else None
        if num is None and known:
            a0, b0 = int(q["idx"][0]), int(q["idx"][-1])
            s0 = seg[a0] if seg is not None else 0

            def dist(t):
                gap = max(t[0] - b0, a0 - t[1], 0)
                other_period = seg is not None and seg[t[0]] != s0 and seg[t[1]] != s0
                return gap + (10 ** 6 if other_period else 0)
            num = min(known, key=dist)[2]
        if num is None and gk:
            num = 1
        by.setdefault(num, []).append(q)
    return sorted(by.items(), key=lambda t: (t[0] is None, t[0] or 0))


def _gk_groups(slot):
    """Place de gardienne séparée par numéro (1 titulaire, 13 remplaçante). Un morceau non lu prend le numéro
    du morceau lu le plus proche dans le temps (un changement de gardienne est rare) ; aucun lu : le 1."""
    pcs = sorted(slot.pieces, key=lambda q: int(q["idx"][0]))
    known = [(int(q["idx"][0]), int(q["idx"][-1]), q["gnum"]) for q in pcs if q.get("gnum") in GK_NUMBERS]
    by = {}
    for q in pcs:
        num = q.get("gnum") if q.get("gnum") in GK_NUMBERS else None
        if num is None and known:
            a, b = int(q["idx"][0]), int(q["idx"][-1])
            num = min(known, key=lambda t: max(t[0] - b, a - t[1], 0))[2]
        by.setdefault(num if num is not None else 1, []).append(q)
    return sorted(by.items())


def _play_mask(pcs, groups, seg, stop, n):
    """R47 : temps de jeu d'une joueuse. Sa place est occupée de la première à la dernière période de jeu où
    une joueuse de cette place est vue (hors champ = toujours dans l'eau). Chaque instant revient à la joueuse
    de la place vue le plus près dans le temps (un remplacement coupe donc la place au bon moment) ; les arrêts
    de jeu ne comptent pas."""
    allp = [q for _, g in groups for q in g]
    ks = [int(seg[int(q["idx"][0])]) for q in allp] + [int(seg[int(q["idx"][-1])]) for q in allp]
    span = (seg >= min(ks)) & (seg <= max(ks))
    mine = np.zeros(n, bool)
    for q in pcs:
        mine[q["idx"]] = True
    obs_any = np.zeros(n, bool)
    for q in allp:
        obs_any[q["idx"]] = True
    f_all = np.flatnonzero(obs_any)
    f_mine = np.flatnonzero(mine)
    if len(f_mine) == 0:
        return np.zeros(n, bool)
    t = np.arange(n)
    k = np.clip(np.searchsorted(f_all, t), 1, len(f_all) - 1) if len(f_all) > 1 else np.zeros(n, int)
    if len(f_all) > 1:
        left, right = f_all[k - 1], f_all[k]
        near = np.where(np.abs(t - left) <= np.abs(right - t), left, right)
    else:
        near = np.full(n, f_all[0])
    return span & mine[near] & ~stop


def consolidate(players, cfg, fps, n, numbers=None, log=print):
    """Ramène les pistes à un effectif de water-polo (au plus 6 de champ + 1 gardienne par équipe)."""
    teams = {"A": cfg.team_a, "B": cfg.team_b}
    seg, stop = stoppages(players, fps, n, with_still=True)
    pieces = split_pieces(players, fps, numbers)
    out, stats = {}, {"pistes": len(players), "morceaux": len(pieces), "doublons": 0, "fantomes": 0}
    gid = 0
    for team in ("A", "B"):
        tc = teams[team]
        for gk in (False, True):
            ps = [p for p in pieces if p["team"] == team and p["gk"] == gk]
            # rangement dans l'ordre du temps (comme un suivi) : chaque morceau continue la place libre
            # dont la dernière position est la plus proche, joignable à la nage
            ps.sort(key=lambda p: int(p["idx"][0]))
            if gk:
                # une seule gardienne à la fois dans l'eau, mais elle peut être remplacée (1 <-> 13) : on range
                # sans contrainte de numéro, puis on sépare la place par numéro lu (plus bas)
                ps = [{**p, "gnum": p["num"], "num": None} for p in ps]
            slots = [_Slot(n) for _ in range(1 if gk else FIELD_SLOTS)]
            for sl in slots:
                sl.seg = seg
            for pc in ps:
                if _duplicate(pc, slots):
                    stats["doublons"] += 1
                    continue
                best, bc = None, None
                cand = slots
                if pc["num"] is not None:
                    # un numéro = une seule joueuse : la place qui le porte déjà ; sinon toute place (une place
                    # déjà numérotée ne l'accepte qu'après un arrêt de jeu : remplacement, voir _Slot.cost)
                    owner = [s for s in slots if any(q["num"] == pc["num"] for q in s.pieces)]
                    if owner:
                        cand = owner if owner[0].cost(pc, fps) is not None else []
                        if not cand:
                            pc = {**pc, "num": None}     # numéro incompatible avec la place : on l'ignore
                            stats["numeros_ignores"] = stats.get("numeros_ignores", 0) + 1
                            cand = slots
                for s in cand:
                    c = s.cost(pc, fps)
                    if c is not None and (bc is None or c < bc):
                        best, bc = s, c
                if best is None:
                    # 7e joueuse au même instant : on garde le plus long des deux (l'autre est le fantôme)
                    rival = _weakest_overlap(pc, slots, fps)
                    if rival is None:
                        stats["fantomes"] += 1
                        continue
                    s, old = rival
                    s.remove(old)
                    stats["fantomes"] += 1
                    if s.cost(pc, fps) is None:
                        s.add(old)
                        continue
                    best = s
                best.add(pc)
            k = 0
            for s in slots:
                if not s.occ.any():
                    continue
                groups = _number_groups(s, gk)
                for num, pcs in groups:
                    gid += 1
                    k += 1
                    tr = np.full((n, 2), np.nan)
                    pix = None
                    for q in pcs:
                        tr[q["idx"]] = q["xy"]
                        if q["pix"] is not None:
                            if pix is None:
                                pix = np.full((n, q["pix"].shape[1]), np.nan)
                            pix[q["idx"]] = q["pix"]
                    if num is not None:
                        label = f"G{tc.label}{num}" if gk else f"{tc.label}{num}"
                    else:
                        label = f"{tc.label}?{k}"
                    jeu = _play_mask(pcs, groups, seg, stop, n)
                    out[gid] = {"jeu": jeu, "cls": "GK" if gk else team, "team": team, "team_name": tc.name, "number": num,
                                "label": label, "traj": tr, "pix": pix,
                                "track_ids": [t for q in pcs for t in q["track_ids"]],
                                "pistes": sorted({q["pid"] for q in pcs}, key=str)}
    stats["joueuses"] = len(out)
    stats["arrets_de_jeu"] = int(seg.max()) if len(seg) else 0
    stats["composition"] = {p["label"]: [str(q) for q in p["pistes"]] for p in out.values()}
    log(f"      effectif : {stats['pistes']} pistes -> {stats['morceaux']} morceaux -> {stats['joueuses']} joueuses "
        f"({stats['doublons']} doublons, {stats['fantomes']} fantômes écartés)")
    return out, stats
