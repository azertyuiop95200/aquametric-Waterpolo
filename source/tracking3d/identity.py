"""R69 : identités des joueuses par raisonnement sur la reconstruction 3D.

Le lecteur de numéros ne lit un bonnet que de temps en temps (bonnet de face, assez grand, pas masqué), et
il se trompe parfois. Le suivi 3D, lui, sait où est chaque joueuse à chaque instant, mais il se perd quand deux
joueuses de la même équipe se croisent. On combine les deux, plus ce qu'on sait par ailleurs :

1. Morceaux sûrs : chaque piste est coupée là où elle saute plus vite qu'une nageuse ne peut aller, et là où
   une coéquipière passe à moins de `CONTACT_M` (risque d'échange d'identité au croisement).
2. Liens : la fin d'un morceau est reliée au début du suivant le plus plausible (même équipe, joignable à la
   nage, dans le prolongement du mouvement). Un lien n'est gardé que s'il est net : aucune autre possibilité
   presque aussi bonne (sinon, au croisement, on ne sait pas qui est qui et on n'invente rien).
3. Chaînes : les morceaux reliés forment une chaîne = une même joueuse. Chaque indice vote pour un numéro :
   lectures du bonnet (pondérées par la confiance), feuille de match (buteuse ou exclue au bon endroit au bon
   moment), réponses de l'utilisateur (prioritaires).
4. Logique d'effectif : un numéro n'est porté que par une joueuse à la fois dans une équipe ; la gardienne
   porte le 1 ou le 13 (le 1 si rien n'est lu) ; une joueuse de champ ne porte ni le 1 ni le 13.

Sortie : pour chaque piste d'origine et chaque instant, le numéro déduit (ou rien) et sa preuve.
"""
from __future__ import annotations

import json
import numpy as np

SWIM_MAX = 2.5       # m/s
JUMP_TOL = 1.2       # m
CONTACT_M = 0.6      # m : deux coéquipières plus proches que ça peuvent échanger leurs pistes
LINK_GAP_S = 4.0     # s : trou maximal entre deux morceaux reliés
LINK_MARGIN_M = 0.5  # m : un lien est net si l'alternative suivante coûte au moins ça de plus
GK_NUMBERS = (1, 13)


def _segments(traj, fps):
    idx = np.where(np.isfinite(traj[:, 0]))[0]
    if len(idx) == 0:
        return []
    cuts = [0]
    for k in range(1, len(idx)):
        dt = (idx[k] - idx[k - 1]) / fps
        if float(np.hypot(*(traj[idx[k]] - traj[idx[k - 1]]))) > JUMP_TOL + SWIM_MAX * dt:
            cuts.append(k)
    cuts.append(len(idx))
    return [idx[a:b] for a, b in zip(cuts[:-1], cuts[1:])]


def read_cuts(evidence, w_min=0.9, n_min=2):
    """R94 : coupes dans une piste là où le numéro lu change franchement (échange de pistes dans une mêlée) :
    un groupe d'au moins n_min lectures sûres d'un numéro suivi d'un groupe d'au moins n_min lectures sûres d'un
    autre numéro (une réponse de l'utilisatrice compte comme un groupe) -> coupe au milieu. {pid: [k, ...]}."""
    by = {}
    for ev in evidence or []:
        num, pid, w = ev.get("numero"), ev.get("pid"), float(ev.get("poids", 0.0))
        if pid is None or not isinstance(num, (int, np.integer)) or w < w_min:
            continue
        by.setdefault(pid, []).append((int(ev["k"]), int(num), w))
    cuts = {}
    for pid, rs in by.items():
        rs.sort()
        groups = []          # [num, k_first, k_last, count, strong]
        for k, num, w in rs:
            if groups and groups[-1][0] == num:
                g = groups[-1]
                g[2] = k; g[3] += 1; g[4] = g[4] or w >= 2.5
            else:
                groups.append([num, k, k, 1, w >= 2.5])
        solid = [g for g in groups if g[3] >= n_min or g[4]]
        for g1, g2 in zip(solid[:-1], solid[1:]):
            if g1[0] != g2[0] and g2[1] > g1[2]:
                cuts.setdefault(pid, []).append((g1[2] + g2[1]) // 2)
    return cuts


def build_pieces(players, fps, contact_m=CONTACT_M, min_len=2, cuts=None):
    """Morceaux sûrs {id, pid, team, gk, idx (images), xy}."""
    ids = list(players)
    n = len(next(iter(players.values()))["traj"]) if players else 0
    pieces = []
    for team in ("A", "B"):
        tids = [i for i in ids if players[i].get("team") == team]
        if not tids:
            continue
        T = np.stack([np.asarray(players[i]["traj"], float) for i in tids])      # (m, n, 2)
        for a, pid in enumerate(tids):
            tr = T[a]
            others = np.delete(T, a, axis=0)
            if len(others):
                d = np.hypot(others[:, :, 0] - tr[None, :, 0], others[:, :, 1] - tr[None, :, 1])
                with np.errstate(all="ignore"):
                    near = np.nanmin(np.where(np.isfinite(d), d, np.inf), axis=0) < contact_m
            else:
                near = np.zeros(n, bool)
            gk = players[pid].get("cls") == "GK"
            for seg in _segments(tr, fps):
                # coupe au milieu de chaque contact (là où les deux sont au plus près)
                cut_at = []
                inside = near[seg]
                k = 0
                while k < len(seg):
                    if inside[k]:
                        j = k
                        while j < len(seg) and inside[j]:
                            j += 1
                        cut_at.append((k + j) // 2)
                        k = j
                    else:
                        k += 1
                # R94 : coupes demandées (changement franc du numéro lu) tombant dans ce segment
                for kc in (cuts or {}).get(pid, []):
                    pos = int(np.searchsorted(seg, kc))
                    if 0 < pos < len(seg):
                        cut_at.append(pos)
                bounds = [0] + sorted({c for c in cut_at if 0 < c < len(seg)}) + [len(seg)]
                for b0, b1 in zip(bounds[:-1], bounds[1:]):
                    s = seg[b0:b1]
                    if len(s) >= min_len:
                        pieces.append({"id": len(pieces), "pid": pid, "team": team, "gk": gk, "idx": s, "xy": tr[s]})
    return pieces


def _end_state(pc, fps, at_end=True, win_s=1.0):
    idx, xy = pc["idx"], pc["xy"]
    w = max(2, int(win_s * fps))
    if at_end:
        sel = slice(max(0, len(idx) - w), len(idx))
        f, p = int(idx[-1]), xy[-1]
    else:
        sel = slice(0, min(len(idx), w))
        f, p = int(idx[0]), xy[0]
    ii, pp = idx[sel], xy[sel]
    v = np.zeros(2)
    if len(ii) >= 2 and ii[-1] > ii[0]:
        v = (pp[-1] - pp[0]) / ((ii[-1] - ii[0]) / fps)
        sp = float(np.hypot(*v))
        if sp > SWIM_MAX:
            v *= SWIM_MAX / sp
    return f, p, v


def link_pieces(pieces, fps, gap_s=LINK_GAP_S, margin_m=LINK_MARGIN_M):
    """Liens nets fin -> début entre morceaux de la même équipe (et même rôle gardienne / champ)."""
    ends = {pc["id"]: _end_state(pc, fps, True) for pc in pieces}
    starts = {pc["id"]: _end_state(pc, fps, False) for pc in pieces}
    cand = []
    by_group = {}
    for pc in pieces:
        by_group.setdefault((pc["team"], pc["gk"]), []).append(pc)
    for grp in by_group.values():
        grp_s = sorted(grp, key=lambda q: int(q["idx"][0]))
        firsts = np.array([int(q["idx"][0]) for q in grp_s])
        for a in grp:
            fe, pe, ve = ends[a["id"]]
            lo = np.searchsorted(firsts, fe + 1)
            hi = np.searchsorted(firsts, fe + int(gap_s * fps) + 1)
            for b in grp_s[lo:hi]:
                if b["id"] == a["id"] or b["pid"] == a["pid"] and int(b["idx"][0]) <= fe:
                    continue
                fs, ps, vs = starts[b["id"]]
                dt = (fs - fe) / fps
                if dt <= 0:
                    continue
                d = float(np.hypot(*(ps - pe)))
                if d > JUMP_TOL + SWIM_MAX * dt:
                    continue
                pred = pe + ve * min(dt, 1.5)
                cost = float(np.hypot(*(ps - pred))) + 0.3 * dt
                if b["pid"] == a["pid"]:
                    cost *= 0.5            # même piste de suivi des deux côtés : le suivi l'avait déjà reliée
                cand.append((cost, a["id"], b["id"]))
    best_out, best_in = {}, {}
    for c, a, b in cand:
        best_out.setdefault(a, []).append((c, b))
        best_in.setdefault(b, []).append((c, a))
    for dct in (best_out, best_in):
        for v in dct.values():
            v.sort()
    links = {}
    used_in = set()
    weak, weak_in = {}, set()
    for c, a, b in sorted(cand):
        if a not in weak and b not in weak_in and c < 2.0:
            weak[a] = b              # meilleure suite plausible, même au croisement (lien « probable »)
            weak_in.add(b)
    for c, a, b in sorted(cand):
        if a in links or b in used_in:
            continue
        alt_out = [x for x, bb in best_out[a] if bb != b and bb not in used_in]
        alt_in = [x for x, aa in best_in[b] if aa != a and aa not in links]
        if (alt_out and alt_out[0] < c + margin_m) or (alt_in and alt_in[0] < c + margin_m):
            continue               # croisement : deux suites presque aussi plausibles, on ne tranche pas
        links[a] = b
        used_in.add(b)
    link_pieces.weak = weak
    return links


def chains(pieces, links):
    nxt = links
    has_prev = set(links.values())
    out = []
    for pc in pieces:
        if pc["id"] in has_prev:
            continue
        ch = [pc["id"]]
        while ch[-1] in nxt:
            ch.append(nxt[ch[-1]])
        out.append(ch)
    return out


def solve(players, fps, evidence, min_weight=1.0, min_share=0.6, contact_m=CONTACT_M, margin_m=LINK_MARGIN_M, hops=4):
    """evidence : liste de {k (image d'analyse), pid (piste) ou xy, team, numero, poids, source}.
    Renvoie (assign, info) : assign[pid] = tableau (n,) de numéros (0 = inconnu) ; info = chaînes et preuves."""
    pieces = build_pieces(players, fps, contact_m)
    links = link_pieces(pieces, fps, margin_m=margin_m)
    chs = chains(pieces, links)
    pc_by = {pc["id"]: pc for pc in pieces}
    # index (pid, k) -> pièce
    owner = {}
    for pc in pieces:
        for k in pc["idx"]:
            owner[(pc["pid"], int(k))] = pc["id"]
    ch_of = {pid_: ci for ci, ch in enumerate(chs) for pid_ in ch}
    votes = [dict() for _ in chs]
    for ev in evidence:
        num = ev.get("numero")
        if not isinstance(num, (int, np.integer)):
            continue
        pcid = owner.get((ev.get("pid"), int(ev["k"])))
        if pcid is None and ev.get("xy") is not None:
            best = None
            for pc in pieces:
                if pc["team"] != ev.get("team"):
                    continue
                j = np.searchsorted(pc["idx"], int(ev["k"]))
                if j < len(pc["idx"]) and pc["idx"][j] == int(ev["k"]):
                    dd = float(np.hypot(*(pc["xy"][j] - ev["xy"])))
                    if dd < ev.get("rayon_m", 1.5) and (best is None or dd < best[0]):
                        best = (dd, pc["id"])
            pcid = best[1] if best else None
        if pcid is None:
            continue
        v = votes[ch_of[pcid]]
        v[int(num)] = v.get(int(num), 0.0) + float(ev.get("poids", 1.0))
    # décision par chaîne, avec les règles d'effectif
    span = [(min(int(pc_by[p]["idx"][0]) for p in ch), max(int(pc_by[p]["idx"][-1]) for p in ch)) for ch in chs]
    team_of = [pc_by[ch[0]]["team"] for ch in chs]
    gk_of = [pc_by[ch[0]]["gk"] for ch in chs]
    ranked = []
    for ci, v in enumerate(votes):
        allowed = {k: w for k, w in v.items() if (k in GK_NUMBERS) == gk_of[ci]}
        tot = sum(allowed.values())
        for num, w in sorted(allowed.items(), key=lambda t: -t[1]):
            if w >= min_weight and w / max(tot, 1e-9) >= min_share:
                ranked.append((w, ci, num))
    ranked.sort(reverse=True)
    label = [0] * len(chs)
    taken = {}       # (team, num) -> liste d'intervalles occupés
    for w, ci, num in ranked:
        if label[ci]:
            continue
        a, b = span[ci]
        occ = taken.setdefault((team_of[ci], num), [])
        if any(not (b < a2 or b2 < a) for a2, b2 in occ):
            continue                  # ce numéro est déjà dans l'eau ailleurs au même moment
        label[ci] = num
        occ.append((a, b))
    # R69b : chaînes sans indice : le numéro passe par les liens « probables » (meilleure suite au croisement)
    # jusqu'à `hops` chaînes plus loin, si les deux côtés ne se contredisent pas et que le numéro est libre
    sure = list(label)
    if hops:
        weak = getattr(link_pieces, "weak", {})
        last_of = {ch[-1]: ci for ci, ch in enumerate(chs)}
        first_of = {ch[0]: ci for ci, ch in enumerate(chs)}
        wprev = {b: a for a, b in weak.items()}

        def walk(ci, fwd):
            for h in range(hops):
                pcid = chs[ci][-1] if fwd else chs[ci][0]
                nb = weak.get(pcid) if fwd else wprev.get(pcid)
                if nb is None:
                    return None
                ci = first_of.get(nb) if fwd else last_of.get(nb)
                if ci is None:
                    return None
                if sure[ci]:
                    return sure[ci]
            return None
        for ci in range(len(chs)):
            if label[ci] or gk_of[ci]:
                continue
            f, b_ = walk(ci, True), walk(ci, False)
            num = f if (f and (b_ is None or b_ == f)) else (b_ if (b_ and f is None) else None)
            if not num:
                continue
            a, b = span[ci]
            occ = taken.setdefault((team_of[ci], num), [])
            if any(not (b < a2 or b2 < a) for a2, b2 in occ):
                continue
            label[ci] = num
            occ.append((a, b))
    # gardienne : 1 par défaut si rien n'est lu, et si le 1 n'est pas déjà porté au même moment
    for ci in range(len(chs)):
        if gk_of[ci] and not label[ci]:
            a, b = span[ci]
            occ = taken.setdefault((team_of[ci], 1), [])
            if not any(not (b < a2 or b2 < a) for a2, b2 in occ):
                label[ci] = 1
                occ.append((a, b))
    n = len(next(iter(players.values()))["traj"]) if players else 0
    assign = {pid: np.zeros(n, int) for pid in players}
    for ci, ch in enumerate(chs):
        if not label[ci]:
            continue
        for p in ch:
            pc = pc_by[p]
            assign[pc["pid"]][pc["idx"]] = label[ci]
    info = {"morceaux": len(pieces), "liens": len(links), "chaines": len(chs),
            "chaines_numerotees": sum(1 for x in label if x),
            "chaines_detail": [{"equipe": team_of[ci], "numero": label[ci] or None, "debut": span[ci][0],
                                "fin": span[ci][1], "votes": votes[ci]} for ci in range(len(chs)) if votes[ci] or label[ci]]}
    return assign, info


def relabel(players_out, asg, orig, n):
    """Après le regroupement en effectif : numéro de chaque instant repris de la piste d'origine (num3d).
    Renvoie la part du temps suivi qui a un numéro."""
    tot = lab = 0
    for p in players_out.values():
        arr = np.zeros(n, int)
        tr = p["traj"]
        for opid in p.get("pistes", []):
            key = opid if opid in orig else (int(opid) if str(opid).isdigit() and int(opid) in orig else None)
            if key is None:
                continue
            o = orig[key]
            same = np.isfinite(tr[:, 0]) & (np.abs(o[:, 0] - tr[:, 0]) < 1e-6) & (np.abs(o[:, 1] - tr[:, 1]) < 1e-6)
            arr[same] = asg[key][same]
        p["num3d"] = arr
        seen = np.isfinite(tr[:, 0])
        tot += int(seen.sum())
        lab += int((arr[seen] > 0).sum())
    return lab / max(1, tot)


def reread(job_dir, players, f_start, stride, per_track=24, rmin=10.0, gap_k=6, log=lambda *a: None):
    """Relit les bonnets dans la vidéo pour une analyse déjà faite (étape sans lectures enregistrées) :
    pour chaque piste, ses `per_track` plus gros bonnets espacés, lus par le lecteur de numéros.
    Renvoie [{k, pid, numero, poids}]."""
    import cv2
    from pathlib import Path
    from . import num_cnn
    from .refine_ball import _context
    from .video import open_video
    from .world_fit import undistort_image
    d = Path(job_dir)
    video = next(d.glob("video.*"), None)
    if video is None:
        return []
    _c, _track, k1 = _context(d)
    reader = job_reader(d)
    wants = {}
    for pid, p in players.items():
        px = p.get("pix")
        if px is None or px.shape[1] < 3:
            continue
        ok = np.where(np.isfinite(px[:, 0]) & (px[:, 2] >= rmin))[0]
        chosen = []
        for k in ok[np.argsort(-px[ok, 2])]:
            if all(abs(int(k) - c) >= gap_k for c in chosen):
                chosen.append(int(k))
            if len(chosen) >= per_track:
                break
        for k in chosen:
            wants.setdefault(k, []).append((pid, float(px[k, 0]), float(px[k, 1]), float(px[k, 2])))
    cap = open_video(str(video))
    reads = []
    last = None
    for i, k in enumerate(sorted(wants)):
        f = int(f_start + k * stride)
        if last is None or f < last or f - last > 30:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        else:
            for _ in range(f - last - 1):
                cap.grab()
        ok, fr = cap.read()
        last = f
        if not ok:
            continue
        fr = undistort_image(fr, k1)
        crops, who = [], []
        for pid, u, v, r in wants[k]:
            cimg = num_cnn.crop(fr, u, v, r)
            if cimg is not None:
                crops.append(cimg)
                who.append(pid)
        if not crops:
            continue
        P = reader.proba(crops)
        for pid, pr in zip(who, P):
            lab = reader.classes[int(pr.argmax())]
            if lab != "x" and float(pr.max()) >= 0.5:
                reads.append({"k": int(k), "pid": pid, "numero": int(lab), "poids": float(pr.max())})
        if i % 200 == 0:
            log(f"      relecture des bonnets : {i}/{len(wants)} images")
    cap.release()
    return reads


ACTOR_TYPES = ("passe", "tir", "coup franc", "perte/interception")


def fill_actors(events, players, fps, max_d=2.5, ball_xy=None):
    """R69/R80 : action sans joueuse attribuée (passe, tir, coup franc, perte) : la joueuse de l'équipe de l'action
    la plus proche du ballon au départ (sur la demi-seconde qui précède : c'est elle qui l'avait en main), si elle
    est à moins de `max_d`. Sans point de départ, la position du ballon reconstituée sert de repère."""
    k_done = 0
    for e in events:
        if e.get("de") is not None or e.get("type") not in ACTOR_TYPES or e.get("equipe") not in ("A", "B"):
            continue
        k = int(round(float(e.get("t_debut_s", 0)) * fps))
        x, y = e.get("x_depart_m"), e.get("y_depart_m")
        if x in (None, "") or y in (None, "") or not np.isfinite(float(x)):
            if ball_xy is None or not 0 <= k < len(ball_xy) or not np.isfinite(ball_xy[k, 0]):
                continue
            x, y = ball_xy[k]
        x, y = float(x), float(y)
        best = None
        win = range(k - int(0.6 * fps), k + 3)
        for pid, p in players.items():
            if p.get("team") != e["equipe"]:
                continue
            tr = p["traj"]
            for kk in win:
                if 0 <= kk < len(tr) and np.isfinite(tr[kk, 0]):
                    d = float(np.hypot(tr[kk, 0] - x, tr[kk, 1] - y))
                    if d <= max_d and (best is None or d < best[0]):
                        best = (d, pid)
        if best is not None:
            e["de"] = best[1]
            e["de_par"] = f"plus proche du ballon ({best[0]:.1f} m)"
            k_done += 1
    return k_done


def credit_saves(events, players, cfg, fps):
    """R80 : arrêt d'un tir crédité à la gardienne de l'équipe qui défend, celle qui est dans sa cage à ce moment
    (une seule gardienne par équipe dans l'eau)."""
    L = cfg.pool.length
    own = {"A": 0.0 if cfg.team_a.defends_left_goal else L, "B": 0.0 if cfg.team_b.defends_left_goal else L}
    n = 0
    for e in events:
        if e.get("type") != "tir" or e.get("issue") != "arrêt" or e.get("equipe") not in ("A", "B"):
            continue
        dfd = "B" if e["equipe"] == "A" else "A"
        k = int(round(float(e.get("t_debut_s", 0)) * fps))
        best = None
        for pid, p in players.items():
            if p.get("team") != dfd or p.get("cls") != "GK":
                continue
            tr = p["traj"]
            for kk in range(k - int(3 * fps), k + int(3 * fps)):
                if 0 <= kk < len(tr) and np.isfinite(tr[kk, 0]):
                    d = abs(tr[kk, 0] - own[dfd]) + abs(kk - k) / fps
                    if best is None or d < best[0]:
                        best = (d, pid)
        if best is not None:
            e["arret_par"] = best[1]
            n += 1
    return n


# ---------------------------------------------------------------------------------------------------------
# R70 : indices sûrs (réponses de l'utilisatrice, feuille de match) et effectif construit sur les chaînes
# ---------------------------------------------------------------------------------------------------------

W_CLAUDE = 3.0          # R89 annulé : les réponses de Claude vérifiées dans la conversation gardent leur source « claude » ; poids plein (sinon Q4 tombe de 41 % à 35 % de temps numéroté)
W_USER = 3.0       # numéro donné par l'utilisatrice sur une ancre
W_SHEET = 0.7       # feuille de match : indice d appoint (le calage du temps est à ± 5 s), départage seulement
W_SHEET_WEAK = 0.4


def _interp_pix(px, maxgap=8):
    out = px.copy()
    f = np.where(np.isfinite(px[:, 0]))[0]
    for a, b in zip(f[:-1], f[1:]):
        if 1 < b - a <= maxgap:
            w = (np.arange(a + 1, b) - a) / (b - a)
            out[a + 1:b] = px[a] + (px[b] - px[a]) * w[:, None]
    return out


def evidence_anchors(raw_labels, players, f_start, stride, names=None):
    """Numéros donnés par l'utilisatrice (page « Numéros des joueuses ») : chaque ancre (image, u, v, r) est
    rattachée à la piste dont le bonnet est à cet endroit sur l'image."""
    names = names or {}
    ids = [pid for pid, p in players.items() if p.get("pix") is not None]
    if not ids:
        return []
    X = np.stack([_interp_pix(np.asarray(players[i]["pix"], float)[:, :2]) for i in ids])
    n = X.shape[1]
    out = []
    for a in raw_labels.values():
        num = a.get("numero")
        if not isinstance(num, int):
            continue
        for fr, u, v, r in a.get("ancres") or []:
            k = int(round((float(fr) - f_start) / stride))
            if not 0 <= k < n:
                continue
            d = np.hypot(X[:, k, 0] - float(u), X[:, k, 1] - float(v))
            if not np.isfinite(d).any():
                continue
            j = int(np.nanargmin(d))
            if d[j] <= max(20.0, 1.5 * float(r)):
                # R89 : un numéro proposé par Claude et pas encore confirmé par l'utilisatrice ne pèse pas plus qu'une
                # bonne lecture du lecteur ; confirmé (source « verification ») ou donné par elle : poids plein.
                claude = a.get("source") == "claude"
                out.append({"k": k, "pid": ids[j], "numero": int(num), "poids": W_CLAUDE if claude else W_USER,
                            "source": "claude" if claude else "utilisatrice"})
    return out


def evidence_official(hyps, players, ball_xy, cfg, fps, start_s=0.0):
    """Feuille de match (buts, exclusions d'une analyse précédente, au temps vidéo calé) -> indices sur les pistes.
    But : la joueuse de l'équipe la plus près du ballon de 8 s avant à 3 s après, nettement plus près que la
    suivante. Exclusion : celle qui rejoint sa ligne de but au bord du bassin (zone de rentrée)."""
    from .official_ids import _exclusion
    out = []
    for h in hyps or []:
        t, num, team, typ = h.get("t_video_s"), h.get("numero"), h.get("equipe"), str(h.get("type", ""))
        if t is None or not isinstance(num, int) or team not in ("A", "B"):
            continue
        f = int(round((float(t) - start_s) * fps))
        if typ.startswith("but") and ball_xy is not None:
            a, b = max(0, f - int(8 * fps)), min(len(ball_xy), f + int(3 * fps))
            best = []
            for pid, p in players.items():
                if p.get("team") != team or p.get("cls") == "GK":
                    continue
                tr = np.asarray(p["traj"], float)[a:b]
                d = np.hypot(tr[:, 0] - ball_xy[a:b, 0], tr[:, 1] - ball_xy[a:b, 1])
                if np.isfinite(d).any():
                    j = int(np.nanargmin(d))
                    best.append((float(d[j]), a + j, pid))
            best.sort()
            if best and best[0][0] <= 2.0 and (len(best) == 1 or best[1][0] >= best[0][0] + 1.0):
                out.append({"k": best[0][1], "pid": best[0][2], "numero": num, "poids": W_SHEET,
                            "source": f"feuille : but {h.get('chrono', '')}"})
        elif typ.startswith("exclusion"):
            c = _exclusion({"equipe": team}, f / fps, players, cfg, fps)
            if c is not None:
                out.append({"k": max(0, f), "pid": c[2], "numero": num,
                            "poids": W_SHEET if c[3] == "confirmée" else W_SHEET_WEAK,
                            "source": f"feuille : exclusion {h.get('chrono', '')}"})
    return out


def build_roster(players, asg, cfg, fps, n, log=lambda *a: None):
    """Effectif construit sur les chaînes numérotées : une joueuse par (équipe, numéro), faite des seuls
    morceaux que le raisonnement 3D a numérotés. Le reste (temps sans numéro sûr) est rangé par l'ancien
    regroupement en effectif, sans numéro (« ? »), sauf la gardienne réunie à la gardienne numérotée."""
    import copy
    from .roster import consolidate, stoppages
    teams = {"A": cfg.team_a, "B": cfg.team_b}
    _seg, stop = stoppages(players, fps, n, with_still=True)
    num_players = {}
    for pid, p in players.items():
        arr = asg.get(pid)
        if arr is None:
            continue
        tr = np.asarray(p["traj"], float)
        for num in np.unique(arr[(arr > 0) & np.isfinite(tr[:, 0])]):
            m = (arr == num) & np.isfinite(tr[:, 0])
            gk = int(num) in GK_NUMBERS and p.get("cls") == "GK"
            key = (p["team"], int(num), gk)
            q = num_players.setdefault(key, {"traj": np.full((n, 2), np.nan), "pix": None, "track_ids": [], "pistes": set()})
            q["traj"][m] = tr[m]
            if p.get("pix") is not None:
                if q["pix"] is None:
                    q["pix"] = np.full((n, p["pix"].shape[1]), np.nan)
                q["pix"][m] = p["pix"][m]
            q["track_ids"] += list(p.get("track_ids", []))
            q["pistes"].add(pid)
    # reste : pistes privées des instants numérotés (et des doublons d'une joueuse numérotée)
    rest = {}
    for pid, p in players.items():
        tr = np.asarray(p["traj"], float).copy()
        arr = asg.get(pid)
        if arr is not None:
            tr[arr > 0] = np.nan
        for (team, _num, _gk), q in num_players.items():
            if team != p["team"]:
                continue
            d = np.hypot(q["traj"][:, 0] - tr[:, 0], q["traj"][:, 1] - tr[:, 1])
            tr[np.isfinite(d) & (d < 1.0)] = np.nan
        if np.isfinite(tr[:, 0]).sum() < 3:
            continue
        r = copy.copy(p)
        r["traj"] = tr
        r["number"] = None
        if p.get("pix") is not None:
            r["pix"] = np.where(np.isfinite(tr[:, :1]), p["pix"], np.nan)
        rest[pid] = r
    out, stats = consolidate(rest, cfg, fps, n, numbers={}, log=log) if rest else ({}, {})
    final = {}
    gid = 0
    for (team, num, gk), q in sorted(num_players.items()):
        gid += 1
        tc = teams[team]
        seen = np.isfinite(q["traj"][:, 0])
        idx = np.flatnonzero(seen)
        jeu = np.zeros(n, bool)
        jeu[idx[0]:idx[-1] + 1] = True
        final[gid] = {"jeu": jeu & ~stop, "cls": "GK" if gk else team, "team": team, "team_name": tc.name,
                      "number": num, "label": f"G{tc.label}{num}" if gk else f"{tc.label}{num}", "traj": q["traj"],
                      "pix": q["pix"], "track_ids": q["track_ids"], "pistes": sorted(q["pistes"], key=str),
                      "source_numero": "raisonnement 3D"}
    by_key = {(p["team"], p["number"], p["cls"] == "GK"): k for k, p in final.items()}
    for p in out.values():
        # R77 : le reste n'a pas de numéro sûr, gardienne comprise (le regroupement lui donnait le 1 par défaut)
        p["number"] = None
        p["label"] = f"{'G' if p.get('cls') == 'GK' else ''}{teams[p['team']].label}?{gid + 1}"
        gid += 1
        final[gid] = p
    stats = dict(stats or {}, joueuses_numerotees_3d=len(num_players), joueuses=len(final))
    log(f"      effectif R70 : {len(num_players)} joueuses numérotées par le raisonnement 3D, {len(final)} au total")
    return final, stats


def roster_3d(players, cfg, fps, n, reads, job_dir=None, results_dir=None, f_start=0, stride=1, start_s=0.0,
              log=lambda *a: None):
    """Tout le raisonnement : indices (lectures + utilisatrice + feuille), chaînes, effectif. Renvoie
    (joueuses, stats) ou (None, None) s'il n'y a aucun indice."""
    import json
    from pathlib import Path
    ev = list(reads or [])
    n_user = n_sheet = 0
    if job_dir is not None:
        try:
            from .num_learn import _raw_labels
            ua = evidence_anchors(_raw_labels(job_dir), players, f_start, stride)
            ev += ua
            n_user = len(ua)
        except Exception as exc:  # noqa: BLE001
            log(f"      (réponses utilisatrice non lues : {exc})")
    if results_dir is not None:
        try:
            rd = Path(results_dir)
            hf, bf = rd / "identites_officielles.json", rd / "ballon_sol.npy"
            if hf.exists() and bf.exists():
                sh = evidence_official(json.loads(hf.read_text(encoding="utf-8")), players, np.load(bf), cfg, fps, start_s)
                ev += sh
                n_sheet = len(sh)
        except Exception as exc:  # noqa: BLE001
            log(f"      (feuille non utilisée pour les identités : {exc})")
    if not ev:
        return None, None
    try:   # R72 : décision bayésienne avec la matrice de confusion mesurée du lecteur
        _C = job_reader(job_dir).C
    except Exception:  # noqa: BLE001
        _C = None
    _JOB_POLICY.clear()
    try:     # R96 : politique propre au quart-temps (ex. raccords plus exigeants là où les pistes se mélangent)
        from pathlib import Path as _P
        _pf = _P(job_dir) / "politique_identites.json" if job_dir else None
        if _pf is not None and _pf.exists():
            _JOB_POLICY.update(json.loads(_pf.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        pass
    asg, inf = solve_map(players, fps, ev, confusion=_C, post_min=0.8)   # R71b : association globale + logique
    out, st = build_roster(players, asg, cfg, fps, n, log=log)
    if results_dir is not None:
        try:   # R73 : liste des joueuses à faire étiqueter (page « Renforcer les numéros »)
            todo = []
            for t in inf.get("a_etiqueter", []):
                t = dict(t)
                t["vignettes"] = [[int(f_start + k * stride), u, v, r] for k, u, v, r in t.pop("vignettes_k")]
                t["debut_frame"] = int(f_start + t.pop("debut_k") * stride)
                t["fin_frame"] = int(f_start + t.pop("fin_k") * stride)
                todo.append(t)
            Path(results_dir, "chaines_a_etiqueter.json").write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log(f"      (liste à étiqueter non écrite : {exc})")
    tot = sum(int(np.isfinite(p["traj"][:, 0]).sum()) for p in out.values())
    lab = sum(int(np.isfinite(p["traj"][:, 0]).sum()) for p in out.values() if p.get("number"))
    st.update(lectures=len(reads or []), reponses_utilisatrice=n_user, indices_feuille=n_sheet, chaines=inf["chaines"],
              chaines_numerotees=inf["chaines_numerotees"], part_temps_numerote_pct=round(100 * lab / max(1, tot), 1))
    log(f"      identités 3D (R70) : {len(reads or [])} lectures + {n_user} réponses + {n_sheet} indices feuille -> "
        f"{inf['chaines_numerotees']}/{inf['chaines']} chaînes numérotées, {st['part_temps_numerote_pct']} % du temps suivi")
    return out, st


def merge_same_numbers(players, events, holder=None):
    """Après la feuille de match : deux joueuses de la même équipe avec le même numéro (une numérotée par le
    raisonnement 3D, l'autre par la feuille) ne font qu'une. Les actions sont reportées sur celle gardée."""
    by = {}
    for pid, p in players.items():
        if p.get("number") is not None:
            by.setdefault((p["team"], p["number"], p.get("cls") == "GK"), []).append(pid)
    remap = {}
    for key, pids in by.items():
        if len(pids) < 2:
            continue
        pids.sort(key=lambda q: (players[q].get("source_numero") != "raisonnement 3D",
                                 -int(np.isfinite(players[q]["traj"][:, 0]).sum())))
        keep = players[pids[0]]
        for q in pids[1:]:
            o = players[q]
            m = np.isfinite(o["traj"][:, 0]) & ~np.isfinite(keep["traj"][:, 0])
            keep["traj"][m] = o["traj"][m]
            if keep.get("jeu") is not None and o.get("jeu") is not None:
                keep["jeu"] = keep["jeu"] | o["jeu"]
            if not keep.get("nom_officiel") and o.get("nom_officiel"):
                keep["nom_officiel"] = o["nom_officiel"]
            remap[q] = pids[0]
            del players[q]
    for e in events:
        for role in ("de", "vers"):
            if e.get(role) in remap:
                e[role] = remap[e[role]]
    if holder is not None:
        for old, new in remap.items():
            holder[holder == old] = new
    for p in players.values():          # numéro venu de la feuille sur une joueuse « ? » : son nom suit
        lab = str(p.get("label") or "")
        if p.get("number") is not None and "?" in lab:
            p["label"] = f"{lab.split('?')[0]}{p['number']}"
    return len(remap)


# ---------------------------------------------------------------------------------------------------------
# R71 : identités par PROBABILITÉS sur tout le quart-temps (physique + lectures + logique d'effectif)
# ---------------------------------------------------------------------------------------------------------
#  - Physique : une nageuse garde son élan. Pour chaque fin de morceau, chaque suite possible reçoit une
#    vraisemblance gaussienne : écart entre la position prédite (vitesse constante) et la position observée
#    (incertitude qui grandit avec la durée du trou), et écart de vitesse avant / après (inertie).
#    Normalisation dans les deux sens (une fin -> une suite, une suite <- une fin) : probabilité de chaque lien.
#  - Lectures : P(lecture n | vraie k) = c si n = k, (1 - c) / 13 sinon (c = confiance du lecteur).
#  - Propagation : croyance de chaque morceau sur les 14 numéros, échangée par les liens (pondérés par leur
#    probabilité), jusqu'à stabilité (propagation de croyance sur le graphe des morceaux).
#  - Logique : effectif de l'équipe (numéros lus au moins une fois), gardienne 1/13, champ ni 1 ni 13,
#    un numéro par joueuse à un instant donné (attribution par ordre de certitude).

SIGMA_POS0 = 0.6     # m : incertitude de position au raccord
SIGMA_POS_DT = 0.8   # m/s : croissance de l'incertitude avec la durée du trou
SIGMA_VEL = 0.9      # m/s : changement de vitesse plausible au raccord
P_NO_LINK = 0.15     # probabilité qu'un morceau n'ait pas de suite (sortie du champ, perte du suivi)


def _link_probs(pieces, fps, gap_s=LINK_GAP_S):
    ends = {pc["id"]: _end_state(pc, fps, True) for pc in pieces}
    starts = {pc["id"]: _end_state(pc, fps, False) for pc in pieces}
    by_group = {}
    for pc in pieces:
        by_group.setdefault((pc["team"], pc["gk"]), []).append(pc)
    rows = []
    for grp in by_group.values():
        grp_s = sorted(grp, key=lambda q: int(q["idx"][0]))
        firsts = np.array([int(q["idx"][0]) for q in grp_s])
        for a in grp:
            fe, pe, ve = ends[a["id"]]
            lo = np.searchsorted(firsts, fe + 1)
            hi = np.searchsorted(firsts, fe + int(gap_s * fps) + 1)
            for b in grp_s[lo:hi]:
                if b["id"] == a["id"]:
                    continue
                fs, ps, vs = starts[b["id"]]
                dt = (fs - fe) / fps
                if dt <= 0 or float(np.hypot(*(ps - pe))) > JUMP_TOL + SWIM_MAX * dt:
                    continue
                pred = pe + ve * min(dt, 2.0)
                sp = SIGMA_POS0 + SIGMA_POS_DT * dt
                e2 = float(np.sum((ps - pred) ** 2)) / sp ** 2 + float(np.sum((vs - ve) ** 2)) / SIGMA_VEL ** 2
                ll = -0.5 * e2 - 2 * np.log(sp) - 0.3 * dt
                if b["pid"] == a["pid"]:
                    ll += 1.0          # le suivi avait déjà relié ces deux morceaux
                rows.append((a["id"], b["id"], ll))
    if not rows:
        return {}
    A = np.array([r[0] for r in rows]); B = np.array([r[1] for r in rows]); L = np.array([r[2] for r in rows])
    W = np.exp(L - L.max())
    nolink = np.exp(np.log(P_NO_LINK) + np.median(L) - L.max())
    # normalisation alternée (Sinkhorn) avec l'option « pas de suite » / « pas de précédent »
    for _ in range(30):
        so = np.zeros(max(A.max(), B.max()) + 1)
        np.add.at(so, A, W)
        W = W / (so[A] + nolink)
        si = np.zeros_like(so)
        np.add.at(si, B, W)
        W = W / (si[B] + nolink)
    return {(int(a), int(b)): float(w) for a, b, w in zip(A, B, W) if w > 0.02}


def solve_prob(players, fps, evidence, contact_m=CONTACT_M, iters=40, damp=0.5, tau=0.6, log=lambda *a: None):
    pieces = build_pieces(players, fps, contact_m)
    links = _link_probs(pieces, fps)
    K = 14
    nums = np.arange(1, K + 1)
    owner = {}
    for pc in pieces:
        for k in pc["idx"]:
            owner[(pc["pid"], int(k))] = pc["id"]
    npc = len(pieces)
    ev_ll = np.zeros((npc, K))
    seen_nums = {"A": {}, "B": {}}
    for ev in evidence:
        num = ev.get("numero")
        if not isinstance(num, (int, np.integer)) or not 1 <= int(num) <= K:
            continue
        pcid = owner.get((ev.get("pid"), int(ev["k"])))
        if pcid is None:
            continue
        c = min(0.97, max(0.2, float(ev.get("poids", 0.7))))
        if c >= 0.97 or ev.get("source") == "utilisatrice":
            c = 0.97
        lik = np.full(K, (1 - c) / (K - 1))
        lik[int(num) - 1] = c
        ev_ll[pcid] += np.log(lik)
        t = pieces[pcid]["team"]
        seen_nums[t][int(num)] = seen_nums[t].get(int(num), 0) + c
    # a priori d'effectif : numéros déjà lus dans l'équipe (les autres restent possibles mais rares)
    prior = np.zeros((npc, K))
    for pc in pieces:
        s = seen_nums[pc["team"]]
        p = np.array([s.get(int(n), 0.0) + 0.05 for n in nums])
        allowed = np.isin(nums, GK_NUMBERS) if pc["gk"] else ~np.isin(nums, GK_NUMBERS)
        p = np.where(allowed, p, 1e-6)
        prior[pc["id"]] = np.log(p / p.sum())
    nbr = [[] for _ in range(npc)]
    for (a, b), w in links.items():
        nbr[a].append((b, w))
        nbr[b].append((a, w))
    local = prior + ev_ll
    bel = np.exp(local - local.max(1, keepdims=True))
    bel /= bel.sum(1, keepdims=True)
    msgs = {}
    for _ in range(iters):
        new = {}
        for a in range(npc):
            for b, w in nbr[a]:
                # message a -> b : croyance de a sans le message venu de b, mélangée selon la probabilité du lien
                la = local[a] + sum(np.log(msgs.get((c_, a), np.full(K, 1.0 / K)) * K) for c_, _ in nbr[a] if c_ != b)
                pa = np.exp(la - la.max()); pa /= pa.sum()
                m = w * pa + (1 - w) / K
                old = msgs.get((a, b))
                new[(a, b)] = m if old is None else damp * old + (1 - damp) * m
        msgs = new
    logb = local.copy()
    for a in range(npc):
        for b, _ in nbr[a]:
            logb[a] += np.log(msgs[(b, a)] * K)
    bel = np.exp(logb - logb.max(1, keepdims=True))
    bel /= bel.sum(1, keepdims=True)
    # logique : un numéro par joueuse à un instant ; attribution par ordre de certitude
    order = sorted(range(npc), key=lambda i: -bel[i].max())
    taken = {}
    label = np.zeros(npc, int)
    for i in order:
        pc = pieces[i]
        a0, b0 = int(pc["idx"][0]), int(pc["idx"][-1])
        for j in np.argsort(-bel[i]):
            if bel[i, j] < tau:
                break
            occ = taken.setdefault((pc["team"], int(nums[j])), [])
            if any(not (b0 < x or y < a0) for x, y in occ):
                continue
            label[i] = int(nums[j])
            occ.append((a0, b0))
            break
    n = len(next(iter(players.values()))["traj"]) if players else 0
    assign = {pid: np.zeros(n, int) for pid in players}
    for i, pc in enumerate(pieces):
        if label[i]:
            assign[pc["pid"]][pc["idx"]] = label[i]
    info = {"morceaux": npc, "liens": len(links), "chaines": npc, "chaines_numerotees": int((label > 0).sum())}
    return assign, info


_JOB_POLICY = {}


def job_reader(job_dir=None):
    """R112 : lecteur de numéros propre au quart-temps si sa politique le demande ({"lecteur": "lecteur_numeros_v12.npz"},
    fichier dans tracking3d/data), sinon le lecteur général. Sert à la relecture ET à la matrice de confusion."""
    from pathlib import Path as _P
    from . import num_cnn
    name = None
    try:
        if job_dir is not None:
            name = json.loads((_P(job_dir) / "politique_identites.json").read_text(encoding="utf-8")).get("lecteur")
    except (OSError, ValueError):
        name = None
    if name:
        f = num_cnn.DATA / _P(str(name)).name
        if f.exists():
            return num_cnn.Reader.load(f)
    return num_cnn.Reader.load()


BRIDGE_OUT_S = 60.0    # s : absence maximale d'une joueuse sortie du champ de la caméra
BRIDGE_LOST_S = 12.0   # s : perte de détection maximale au milieu de l'image
EDGE_FRAC = 0.07       # bord de l'image : 7 % de la largeur (ou de la hauteur en bas)


def _edge_state(players, pc, fps, at_end, W, H):
    """Où le morceau finit (ou commence) dans l'image : « bord » si la joueuse sort (ou entre) du champ de la caméra."""
    px = players[pc["pid"]].get("pix")
    if px is None:
        return None
    idx = pc["idx"]
    w = max(2, int(1.0 * fps))
    sel = idx[-w:] if at_end else idx[:w]
    pts = px[sel]
    ok = np.isfinite(pts[:, 0])
    if not ok.any():
        return None
    u, v = (pts[ok][-1] if at_end else pts[ok][0])[:2]
    return bool(u < EDGE_FRAC * W or u > (1 - EDGE_FRAC) * W or v > (1 - EDGE_FRAC) * H)


def bridge_chains(final, pc_by, players, fps, votes, conflict_w=1.0, log=lambda *a: None):
    """R110b : recollage par élimination (règle de l'utilisatrice). En suivant le temps, équipe par équipe :
    une chaîne qui s'arrête au bord de l'image = joueuse sortie du champ de la caméra ; une chaîne qui commence au
    bord = joueuse qui revient. Si, à ce retour, une SEULE joueuse de l'équipe (même rôle) est sortie et pas encore
    revenue (et aucune autre n'a été perdue de vue au milieu de l'image dans les 12 dernières secondes), c'est
    elle : on relie les deux chaînes. Sinon on ne relie que si un seul des numéros lus correspond. Interdit :
    deux numéros sûrs différents, distance impossible à la nage."""
    if len(final) < 2:
        return final, 0
    allpx = [players[pid].get("pix") for pid in players if players[pid].get("pix") is not None]
    if not allpx:
        return final, 0
    U = np.concatenate([np.asarray(a_, float)[:, 0] for a_ in allpx])
    V = np.concatenate([np.asarray(a_, float)[:, 1] for a_ in allpx])
    if not np.isfinite(U).any():
        return final, 0
    W, H = float(np.nanmax(U)), float(np.nanmax(V))
    info = []
    for ch in final:
        a_, b_ = pc_by[ch[0]], pc_by[ch[-1]]
        v = votes(ch)
        info.append(dict(team=a_["team"], gk=a_["gk"], f0=int(a_["idx"][0]), f1=int(b_["idx"][-1]),
                         p0=a_["xy"][0], p1=b_["xy"][-1], e0=_edge_state(players, a_, fps, False, W, H),
                         e1=_edge_state(players, b_, fps, True, W, H),
                         strong={k for k, w in v.items() if w >= conflict_w},
                         top=max(v.items(), key=lambda t: t[1])[0] if v else None))
    nxt = {}
    nb = {"unique": 0, "numero": 0}
    groups = {}
    for i, A in enumerate(info):
        groups.setdefault((A["team"], A["gk"]), []).append(i)
    for key, ids in groups.items():
        evs = sorted([(info[i]["f1"], 1, i) for i in ids] + [(info[i]["f0"], 0, i) for i in ids])
        out_open, lost = {}, {}                       # chaîne -> image de sortie (bord) / perte (milieu)
        for f, kind, i in evs:
            if kind == 1:                                # fin de chaîne
                (out_open if info[i]["e1"] else lost)[i] = f
                continue
            for d_ in (out_open, lost):
                for j in [j for j, fj in d_.items() if (f - fj) / fps > (BRIDGE_OUT_S if d_ is out_open else BRIDGE_LOST_S)]:
                    del d_[j]
            if not info[i]["e0"]:
                continue
            B = info[i]
            ok = []
            for j, fj in out_open.items():
                A = info[j]
                dt = (B["f0"] - A["f1"]) / fps
                if dt <= 0 or (A["strong"] and B["strong"] and not (A["strong"] & B["strong"])):
                    continue
                if not (np.isfinite(A["p1"]).all() and np.isfinite(B["p0"]).all()):
                    continue
                if float(np.hypot(*(B["p0"] - A["p1"]))) > 2.0 + 1.6 * dt:
                    continue
                ok.append(j)
            pick = None
            if len(ok) == 1 and len(out_open) == 1 and not lost:
                pick, how = ok[0], "unique"
            elif B["top"] is not None:
                same = [j for j in ok if info[j]["top"] == B["top"]]
                if len(same) == 1:
                    pick, how = same[0], "numero"
            if pick is not None:
                nxt[pick] = i
                nb[how] += 1
                del out_open[pick]
    if not nxt:
        return final, 0
    has_prev = set(nxt.values())
    merged = []
    for i in range(len(final)):
        if i in has_prev:
            continue
        grp, k = list(final[i]), i
        while k in nxt:
            k = nxt[k]
            grp += final[k]
        merged.append(grp)
    log(f"R110 recollage par élimination : {len(nxt)} raccords {nb}, {len(final)} → {len(merged)} chaînes")
    bridge_chains.stats = dict(raccords=len(nxt), **nb)
    return merged, len(nxt)


def _policy():
    """R93 : politique de numérotation lue à chaque résolution (modifiable sans redémarrer) ; R96 : celle du
    quart-temps en cours (politique_identites.json dans son dossier) complète et remplace la politique générale."""
    out = {}
    try:
        from pathlib import Path
        f = Path(__file__).resolve().parent / "data" / "politique_identites.json"
        out = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:  # noqa: BLE001
        out = {}
    return {**out, **_JOB_POLICY}


def solve_map(players, fps, evidence, contact_m=CONTACT_M, no_link_p=0.25, min_weight=1.0, min_share=0.6,
              conflict_w=1.0, confusion=None, post_min=0.9, log=lambda *a: None):
    """R71b : association la plus probable sur tout le quart-temps, puis logique.
    1. Physique : probabilité de chaque raccord (élan conservé, incertitude croissante avec le trou) ;
       association globale optimale (chaque fin a au plus une suite, chaque début au plus un précédent),
       au lieu de décider croisement par croisement.
    2. Probabilités : chaque chaîne vote pour un numéro (lectures pondérées par leur confiance).
    3. Logique : si une chaîne porte deux numéros solidement lus, deux joueuses y sont mélangées : on la coupe
       au raccord le moins probable entre les deux lectures, et on recommence. Puis un numéro par joueuse à un
       instant, gardienne 1/13."""
    from scipy.optimize import linear_sum_assignment
    pieces = build_pieces(players, fps, contact_m,
                          cuts=read_cuts(evidence) if _policy().get("coupe_lectures") else None)
    lp = _link_probs(pieces, fps)
    npc = len(pieces)
    BIG = 1e6
    C = np.full((2 * npc, 2 * npc), BIG)
    for (a, b), w in lp.items():
        C[a, b] = -np.log(max(w, 1e-6))
    no_link_p = float(_policy().get("no_link_p", no_link_p))   # R93 : raccords plus exigeants si réglé
    nl = -np.log(no_link_p)
    C[np.arange(npc), npc + np.arange(npc)] = nl          # fin sans suite
    C[npc + np.arange(npc), np.arange(npc)] = nl          # début sans précédent
    C[npc:, npc:] = 0.0
    r, c = linear_sum_assignment(C)
    nxt, wlink = {}, {}
    for a, b in zip(r, c):
        if a < npc and b < npc and C[a, b] < BIG:
            nxt[a] = b
            wlink[(a, b)] = lp[(a, b)]
    has_prev = set(nxt.values())
    chs = []
    for pc in pieces:
        if pc["id"] in has_prev:
            continue
        ch = [pc["id"]]
        while ch[-1] in nxt and len(ch) < 100000:
            ch.append(nxt[ch[-1]])
        chs.append(ch)
    owner = {}
    for pc in pieces:
        for k in pc["idx"]:
            owner[(pc["pid"], int(k))] = pc["id"]
    ev_by = {}
    for ev in evidence:
        num = ev.get("numero")
        if not isinstance(num, (int, np.integer)):
            continue
        pcid = owner.get((ev.get("pid"), int(ev["k"])))
        if pcid is not None:
            ev_by.setdefault(pcid, []).append((int(num), float(ev.get("poids", 1.0))))

    def votes(ch):
        v = {}
        for p in ch:
            for num, w in ev_by.get(p, []):
                v[num] = v.get(num, 0.0) + w
        return v
    # logique : coupe des chaînes qui portent deux numéros solides
    final, todo, n_split = [], list(chs), 0
    while todo:
        ch = todo.pop()
        v = votes(ch)
        strong = sorted([(w, k) for k, w in v.items() if w >= conflict_w], reverse=True)
        if len(strong) < 2:
            final.append(ch)
            continue
        k1, k2 = strong[0][1], strong[1][1]
        pos = [(i, num) for i, p in enumerate(ch) for num, _ in ev_by.get(p, []) if num in (k1, k2)]
        best = None
        for (i, a), (j, b) in zip(pos[:-1], pos[1:]):
            if a == b or j == i:
                continue
            for t in range(i, j):
                w = wlink.get((ch[t], ch[t + 1]), 1.0)
                if best is None or w < best[0]:
                    best = (w, t)
        if best is None:
            final.append(ch)
            continue
        t = best[1]
        todo += [ch[:t + 1], ch[t + 1:]]
        n_split += 1
    pc_by = {pc["id"]: pc for pc in pieces}
    n_bridge = 0
    if _policy().get("pont_hors_champ", True):
        final.sort(key=lambda ch: int(pc_by[ch[0]]["idx"][0]))
        final, n_bridge = bridge_chains(final, pc_by, players, fps, votes, conflict_w=conflict_w, log=log)
    span = [(min(int(pc_by[p]["idx"][0]) for p in ch), max(int(pc_by[p]["idx"][-1]) for p in ch)) for ch in final]
    team_of = [pc_by[ch[0]]["team"] for ch in final]
    gk_of = [pc_by[ch[0]]["gk"] for ch in final]
    ranked = []
    if confusion is not None:
        # R72 : décision bayésienne. P(lecture n | vraie k) = matrice de confusion mesurée du lecteur ;
        # réponse de l'utilisatrice : quasi certaine. Postérieure sur les numéros permis (champ / gardienne).
        Cm = np.asarray(confusion, float)[:14, :14] + 1e-3
        Cm = Cm / Cm.sum(1, keepdims=True)
        allowed_f = np.array([n not in GK_NUMBERS for n in range(1, 15)])
        pol = _policy()
        for ci, ch in enumerate(final):
            ll = np.zeros(14)
            nev = 0
            strong = False
            for p in ch:
                for num, w in ev_by.get(p, []):
                    if not 1 <= num <= 14:
                        continue
                    nev += 1
                    if w >= 2.5:                  # réponse de l'utilisatrice
                        strong = True
                        l = np.full(14, np.log(0.03 / 13)); l[num - 1] = np.log(0.97)
                    else:
                        l = np.log(Cm[:, num - 1]) * min(1.0, max(0.3, w))
                    ll += l
            if not nev:
                continue
            ok = ~allowed_f if gk_of[ci] else allowed_f
            ll = np.where(ok, ll, -np.inf)
            post = np.exp(ll - ll.max()); post /= post.sum()
            k = int(post.argmax())
            # R93 : politique de prudence (tracking3d/data/politique_identites.json). Mesure sur Q4 (bonnets tirés au
            # hasard, relus à la main) : les chaînes numérotées par les seules lectures sont fausses 4 fois sur 5 ;
            # celles qui portent une réponse de l'utilisatrice sont justes à 89 %.
            if not strong and (post[k] < pol.get("post_min_sans_reponse", post_min)
                               or nev < pol.get("lectures_min_sans_reponse", 0)):
                continue
            if post[k] >= post_min:
                ranked.append((float(post[k]) + 0.01 * nev, ci, k + 1))
    else:
        for ci, ch in enumerate(final):
            v = {k: w for k, w in votes(ch).items() if (k in GK_NUMBERS) == gk_of[ci]}
            tot = sum(v.values())
            for k, w in v.items():
                if w >= min_weight and w / max(tot, 1e-9) >= min_share:
                    ranked.append((w, ci, k))
    ranked.sort(reverse=True)
    label = [0] * len(final)
    taken = {}
    for w, ci, k in ranked:
        if label[ci]:
            continue
        a, b = span[ci]
        occ = taken.setdefault((team_of[ci], k), [])
        if any(not (b < x or y < a) for x, y in occ):
            continue
        label[ci] = k
        occ.append((a, b))
    # R77 : pas de numéro par défaut pour la gardienne (elle peut être remplacée par la n°13, cas de Marseille).
    # R78 : logique de la gardienne : une seule par équipe dans l'eau. Un morceau de gardienne non lu prend le
    # numéro de la gardienne lue la plus proche dans le temps (même équipe) ; entre deux lectures différentes
    # (remplacement), la coupure se fait au plus près. Sans aucune lecture dans le quart-temps : non identifiée.
    gk_read = {}
    for ci in range(len(final)):
        if gk_of[ci] and label[ci]:
            gk_read.setdefault(team_of[ci], []).append((span[ci][0], span[ci][1], label[ci]))
    def near_goal(ch, m=5.0):
        # R111 : une gardienne reste près de son but ; une chaîne « gardienne » qui joue loin des deux buts est une
        # joueuse de champ mal classée : elle ne prend pas le numéro de la gardienne par proximité
        xs = np.concatenate([pc_by[p]["xy"][:, 0] for p in ch])
        xs = xs[np.isfinite(xs)]
        if not len(xs):
            return False
        xm = float(np.median(xs))
        return min(xm, 25.0 - xm) <= m
    for ci in range(len(final)):
        if gk_of[ci] and not label[ci] and gk_read.get(team_of[ci]) and near_goal(final[ci]):
            a, b = span[ci]
            label[ci] = min(gk_read[team_of[ci]], key=lambda t: max(t[0] - b, a - t[1], 0))[2]
    n = len(next(iter(players.values()))["traj"]) if players else 0
    assign = {pid: np.zeros(n, int) for pid in players}
    for ci, ch in enumerate(final):
        if label[ci]:
            for p in ch:
                assign[pc_by[p]["pid"]][pc_by[p]["idx"]] = label[ci]
    # R73 : chaînes à faire étiqueter (sans numéro sûr, les plus longues d'abord : une réponse = toute la chaîne)
    todo_ = []
    for ci, ch in enumerate(final):
        if label[ci]:
            continue
        dur = sum(len(pc_by[p]["idx"]) for p in ch) / fps
        if dur < 3.0:
            continue
        cand = []
        for p in ch:
            pc = pc_by[p]
            px = players[pc["pid"]].get("pix")
            if px is None or px.shape[1] < 3:
                continue
            for k in pc["idx"]:
                if np.isfinite(px[k, 0]) and px[k, 2] >= 9:
                    cand.append((float(px[k, 2]), int(k), float(px[k, 0]), float(px[k, 1])))
        cand.sort(reverse=True)
        picks = []
        for r_, k, u, v in cand:
            if all(abs(k - q[0]) >= int(2 * fps) for q in picks):
                picks.append((k, u, v, r_))
            if len(picks) >= 4:
                break
        if not picks:
            continue
        v_ = votes(final[ci])
        todo_.append({"chaine": ci, "equipe": team_of[ci], "gardienne": bool(gk_of[ci]), "duree_s": round(dur, 1),
                      "debut_k": span[ci][0], "fin_k": span[ci][1], "vignettes_k": picks,
                      "lectures": {str(k): round(w, 2) for k, w in sorted(v_.items(), key=lambda t: -t[1])[:3]}})
    todo_.sort(key=lambda t: -t["duree_s"])
    info = {"morceaux": npc, "liens": len(nxt), "raccords_hors_champ": n_bridge, "chaines": len(final), "chaines_numerotees": sum(1 for x in label if x),
            "coupes_logiques": n_split, "a_etiqueter": todo_}
    return assign, info
