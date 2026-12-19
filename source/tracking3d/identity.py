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


def build_pieces(players, fps, contact_m=CONTACT_M, min_len=2):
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
                bounds = [0] + [c for c in cut_at if 0 < c < len(seg)] + [len(seg)]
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


def reread(job_dir, players, f_start, stride, per_track=8, rmin=11.0, gap_k=8, log=lambda *a: None):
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
    reader = num_cnn.Reader.load()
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


ACTOR_TYPES = ("passe", "tir", "coup franc")


def fill_actors(events, players, fps, max_d=2.5):
    """R69 : action sans joueuse attribuée (passe, tir, coup franc) : la joueuse de l'équipe de l'action la plus
    proche du ballon au départ, si elle est à moins de `max_d` (reconstruction 3D). Renvoie le nombre complété."""
    k_done = 0
    for e in events:
        if e.get("de") is not None or e.get("type") not in ACTOR_TYPES or e.get("equipe") not in ("A", "B"):
            continue
        x, y = e.get("x_depart_m"), e.get("y_depart_m")
        if x is None or y is None or x == "" or not np.isfinite(float(x)):
            continue
        k = int(round(float(e.get("t_debut_s", 0)) * fps))
        best = None
        for pid, p in players.items():
            if p.get("team") != e["equipe"]:
                continue
            tr = p["traj"]
            for kk in (k, k - 1, k + 1, k - 2, k + 2, k - 3, k + 3):
                if 0 <= kk < len(tr) and np.isfinite(tr[kk, 0]):
                    d = float(np.hypot(tr[kk, 0] - float(x), tr[kk, 1] - float(y)))
                    if d <= max_d and (best is None or d < best[0]):
                        best = (d, pid)
                    break
        if best is not None:
            e["de"] = best[1]
            e["de_par"] = f"plus proche du ballon ({best[0]:.1f} m)"
            k_done += 1
    return k_done


# ---------------------------------------------------------------------------------------------------------
# R70 : indices sûrs (réponses de l'utilisatrice, feuille de match) et effectif construit sur les chaînes
# ---------------------------------------------------------------------------------------------------------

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
                out.append({"k": k, "pid": ids[j], "numero": int(num), "poids": W_USER, "source": "utilisatrice"})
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
        if p.get("cls") == "GK" and p.get("number") is not None and (p["team"], p["number"], True) in by_key:
            g = final[by_key[(p["team"], p["number"], True)]]
            m = np.isfinite(p["traj"][:, 0]) & ~np.isfinite(g["traj"][:, 0])
            g["traj"][m] = p["traj"][m]
            g["jeu"] = g["jeu"] | p.get("jeu", np.zeros(n, bool))
            continue
        if p.get("cls") != "GK":
            p["number"] = None
            p["label"] = f"{teams[p['team']].label}?{gid + 1}"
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
    asg, inf = solve(players, fps, ev)
    out, st = build_roster(players, asg, cfg, fps, n, log=log)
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
