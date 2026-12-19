"""Calibration du suivi vidéo et préparation de son résultat (pur Python, sans FastAPI) — P0-10.

Repère bassin : x le long de la longueur (0 = ligne de but gauche vue depuis la caméra), y en largeur
(0 = bord côté caméra). Rien n'est deviné : une calibration incohérente est refusée avec la raison.

Aucune mesure manuelle : les repères sont obtenus par la calibration automatique (tracking3d/autocalib.py),
qui retrouve la caméra à partir des lignes du bassin, puis projette les repères réglementaires dans l'image.
"""
import math

from analytics.head_height import DEFAULT_HEAD_HEIGHT_M
from analytics.pool import Pool, fit_homography

MAX_POINTS = 24
MAX_CALIBRATION_ERROR_M = 1.0   # au-delà, repères incohérents (mauvais clic ou mauvais repère choisi)


def landmarks(pool: Pool) -> list[dict]:
    """Repères réglementaires visibles sur les bords (x : longueur depuis le but gauche ; y : 0 = bord côté caméra)."""
    L, W = pool.length, pool.width
    out = []
    for side, y, label in (("proche", 0.0, "bord côté caméra"), ("loin", W, "bord opposé")):
        for x, name in ((0.0, "ligne de but gauche"), (2.0, "2 m gauche"), (5.0, "5 m gauche"), (6.0, "6 m gauche"),
                        (L / 2, "milieu"), (L - 6.0, "6 m droite"), (L - 5.0, "5 m droite"), (L - 2.0, "2 m droite"),
                        (L, "ligne de but droite")):
            out.append({"key": f"{name}|{side}", "label": f"{name.capitalize()} × {label}", "x": x, "y": y})
    return out


AUTO_WINDOW_S = 90.0

# Attribution des équipes par couleur de bonnet (P1-96). « separation » = écart entre les 2 couleurs apprises / dispersion
# moyenne autour de chacune (``analytics.teams.fit_team_colours``). Mesuré : un seul nuage de couleurs (une seule
# couleur de bonnet vue, ou peau/reflets) coupé en deux par les k-moyennes donne ≈ 1,3–2,3 ; deux bonnets de teintes
# proches ≈ 3,8 ; la vidéo synthétique ≈ 14. Sous 2,5 les « équipes » A/B du suivi ne sont pas des équipes démontrées.
MIN_TEAM_SEPARATION = 2.5
MIN_TEAM_SHARE = 0.15     # une « équipe » avec moins de 15 % des têtes = autre chose (peau, plots, reflets)


def team_split_note(quality: dict | None) -> str | None:
    """Avertissement si l'attribution A/B du suivi n'est pas fiable ; None si elle l'est ou n'est pas mesurée."""
    q = quality or {}
    problems = []
    sep = q.get("separation_couleurs")
    try:
        sep = None if sep is None else float(sep)
    except (TypeError, ValueError):
        sep = None
    if sep is not None and sep < MIN_TEAM_SEPARATION:
        problems.append(f"couleurs de bonnet peu distinctes (séparation {f'{sep:.1f}'.replace('.', ',')}, fiable à partir de "
                        f"{MIN_TEAM_SEPARATION:g})")
    sizes = [int(x or 0) for x in (q.get("tailles_clusters") or [])[:2]]
    total = sum(sizes)
    if len(sizes) == 2 and total > 0 and min(sizes) / total < MIN_TEAM_SHARE:
        problems.append(f"une des deux couleurs ne regroupe que {100 * min(sizes) / total:.0f} % des têtes détectées")
    if not problems:
        return None
    return ("Attribution des équipes du suivi NON FIABLE : " + " ; ".join(problems)
            + ". Les mesures par équipe du suivi vidéo (occupation, bloc, distances, marquage) ne sont pas exploitables.")


POOL_LENGTH_FIX_MATCH = "corrigez la longueur dans « Coder le match » puis relancez le suivi"
POOL_LENGTH_FIX_T3D = "corrigez la longueur du bassin dans les réglages de l'analyse Tracking 3D puis relancez-la"


def pool_length_note(cal: dict | None, length_m: float, fix: str = POOL_LENGTH_FIX_MATCH) -> str | None:
    """P1-635 : avertissement si la ligne d'eau du bord opposé s'ajuste nettement mieux à une autre longueur de
    terrain que celle réglée (calibration seule ou majorité des parties d'une vidéo en plusieurs fichiers)."""
    cal = cal or {}
    parts = cal.get("parties") or []
    if parts:
        sus = [p.get("longueur_suspecte_m") for p in parts]
        top = max(set(sus), key=sus.count) if sus else None
        suspect = top if top is not None and sus.count(top) * 2 > len(sus) else None
    else:
        suspect = cal.get("longueur_suspecte_m")
    try:
        suspect = float(suspect) if suspect is not None else None
    except (TypeError, ValueError):
        suspect = None
    if suspect is None or abs(suspect - float(length_m)) < 1.0:
        return None
    fmt = lambda v: f"{v:g}".replace(".", ",")
    return (f"Longueur du terrain à vérifier : la ligne d'eau du bord opposé correspond nettement mieux à un terrain "
            f"de {fmt(suspect)} m qu'aux {fmt(float(length_m))} m réglés. Si le bassin mesure {fmt(suspect)} m, "
            f"{fix} : avec une longueur fausse, positions, distances, cartes et zones sont faussées.")


AUTO_CALIBRATION_NOTE = ("calibration automatique : « erreur_calibration_m » = écart d'ajustement sur la ligne d'eau du "
                         "bord opposé seulement ; côté caméra non contrôlé (jusqu'à ~0,8 m d'écart mesuré sur vidéo "
                         "synthétique) — positions et distances à ~1 m près, à vérifier")


def auto_points(video, pool: Pool, start_s: float = 0.0, end_s: float | None = None, duration_s: float = 0.0):
    """Repères (u, v, x, y) calculés sans clic : caméra retrouvée par la calibration automatique sur une fenêtre
    du segment, puis repères du bassin projetés dans l'image clé. Retourne (image_cle_s, points, qualité).
    Lève ValueError avec la raison si le bassin n'est pas reconnu."""
    import numpy as np
    from tracking3d.autocalib import AutoCalibError, auto_calibrate_long

    end = min(x for x in (end_s, duration_s or None, start_s + AUTO_WINDOW_S) if x)
    if end <= start_s:
        raise ValueError("Plage d'analyse invalide.")
    # P1-411 : pixels non carrés (HDV 1440×1080 en 4:3…) : la calibration automatique modélise une caméra à pixels
    # carrés. Elle tourne alors sur une copie temporaire de la fenêtre en pixels carrés ; les repères sont ramenés
    # dans l'image stockée (x ÷ rapport), celle que lisent le suivi et les clics.
    import tempfile
    from services.video_duration import square_pixel_window
    key_s = float(start_s + min(10.0, (end - start_s) / 2))
    with tempfile.TemporaryDirectory() as tmp:
        source, shift, aspect = square_pixel_window(video, start_s, end, tmp)
        try:
            track = auto_calibrate_long(str(source), start_s - shift, end - shift, pool.length, pool.width)
        except AutoCalibError as exc:
            raise ValueError(f"Calibration automatique impossible : {exc} Choisissez une plage où les lignes et les "
                             "buts du bassin sont visibles (plan large).") from None
    cam = track.camera_at(key_s - shift)
    w, h = (int(v) for v in track.image_size)
    marks = landmarks(pool)
    X = np.array([[m["x"], m["y"], 0.0] for m in marks], float)
    depth = (X @ cam.R.T + cam.t)[:, 2]
    uv = np.asarray(cam.project(X), float)
    if aspect != 1.0:
        uv[:, 0] /= aspect
        w = int(round(w / aspect))
    points = [[round(float(u), 2), round(float(v), 2), m["x"], m["y"]]
              for (u, v), z, m in zip(uv, depth, marks) if z > 0 and 2 <= u <= w - 2 and 2 <= v <= h - 2]
    if len(points) < 4:
        raise ValueError("Calibration automatique : moins de 4 repères du bassin visibles à l'image clé. "
                         "Choisissez une plage filmée en plan large.")
    return key_s, points[:MAX_POINTS], dict(getattr(track, "quality", {}) or {})


def validate_calibration(payload: dict, pool: Pool, frame_size: tuple[int, int], duration_s: float) -> dict:
    """Calibration propre (ValueError sinon) : ≥ 4 repères distincts dans l'image et dans le bassin, homographie
    calculable et cohérente (erreur moyenne ≤ 1 m quand il y a plus de 4 repères pour la mesurer)."""
    if not isinstance(payload, dict):
        raise ValueError("Calibration illisible.")
    w, h = frame_size
    raw = payload.get("points")
    if not isinstance(raw, list) or not 4 <= len(raw) <= MAX_POINTS:
        raise ValueError(f"Cliquez au moins 4 repères (au plus {MAX_POINTS}).")
    points = []
    for item in raw:
        try:
            u, v, x, y = (float(item[k]) for k in range(4))
        except (TypeError, ValueError, IndexError, KeyError):
            raise ValueError("Repère illisible.")
        if not (0 <= u <= w and 0 <= v <= h):
            raise ValueError("Repère cliqué hors de l'image.")
        if not (-0.01 <= x <= pool.length + 0.01 and -0.01 <= y <= pool.width + 0.01):
            raise ValueError("Repère hors du bassin.")
        points.append([round(u, 2), round(v, 2), x, y])
    if len({(p[2], p[3]) for p in points}) != len(points):
        raise ValueError("Le même repère du bassin est utilisé deux fois.")
    if len({(round(p[0]), round(p[1])) for p in points}) != len(points):
        raise ValueError("Deux repères cliqués au même endroit de l'image.")
    _, err = fit_homography([p[:2] for p in points], [p[2:] for p in points])
    if len(points) > 4 and err > MAX_CALIBRATION_ERROR_M:
        raise ValueError(f"Repères incohérents (écart moyen {f'{err:.2f}'.replace('.', ',')} m) : vérifiez chaque clic et le repère choisi.")
    try:
        key_s = float(payload.get("image_cle_s") or 0.0)
        step = float(payload.get("pas_s") or 0.5)
        half = payload.get("mi_temps_s")
        half = float(half) if half not in (None, "") else None
        start = float(payload.get("debut_s") or 0.0)
        end = payload.get("fin_s")
        end = float(end) if end not in (None, "") else None
    except (TypeError, ValueError):
        raise ValueError("Instant illisible.")
    if not 0 <= key_s <= max(duration_s, 0.0) + 1:
        raise ValueError("Instant de l'image hors de la vidéo.")
    if step not in (0.2, 0.5, 1.0):
        raise ValueError("Pas d'analyse : 0,2, 0,5 ou 1 s.")
    if half is not None and not 0 < half < duration_s + 1:
        raise ValueError("Instant de la mi-temps hors de la vidéo.")
    # P1-287 : « inf » / « nan » (chaîne ou littéral JSON Infinity / NaN) passaient ces comparaisons : plage absurde
    # enregistrée (début infini = aucune image, NaN = comparaisons toujours fausses dans le suivi).
    if not math.isfinite(start) or (end is not None and not math.isfinite(end)) \
            or start < 0 or (end is not None and end <= start):
        raise ValueError("Plage d'analyse invalide.")
    attack_a = payload.get("attaque_A") or "droite"
    if attack_a not in ("droite", "gauche"):
        raise ValueError("But attaqué par l'équipe A : droite ou gauche.")
    return {"categorie": "hommes" if pool.length >= 30 else "femmes", "longueur_m": pool.length, "image_cle_s": key_s, "points": points,
            "attaque": {"A": attack_a, "B": "gauche" if attack_a == "droite" else "droite"},
            "mi_temps_s": half, "pas_s": step, "debut_s": start, "fin_s": end, "erreur_m": round(err, 3),
            "erreur_mesurable": len(points) > 4, "hauteur_tete_m": DEFAULT_HEAD_HEIGHT_M}


def compact(result: dict) -> dict:
    frames = [{"t": round(f["t"], 3), "players": [{"team": p["team"], "x": round(p["x"], 2), "y": round(p["y"], 2),
                                                   "gk": bool(p.get("gk"))} for p in f["players"]]}
              for f in result["frames"]]
    tracks = {str(k): {"team": v["team"], "points": [[round(t, 3), round(x, 2), round(y, 2)] for t, x, y in v["points"]]}
              for k, v in result["tracks"].items()}
    quality = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in result["quality"].items()}
    return {"frames": frames, "tracks": tracks, "quality": quality, "attack": result["attack"]}


def halftime_from_coding(csv_text: str) -> float | None:
    """Instant vidéo de la mi-temps déduit du codage : entre le dernier instant vidéo codé en P1–P2 et le premier
    en P3–P4 (None si l'un manque ou s'ils se chevauchent)."""
    if not csv_text:
        return None
    from analytics import events as ev
    rows, _ = ev.load_events(csv_text)
    first = [e["video_s"] for e in rows if e.get("video_s") is not None and e["periode"] <= 2]
    second = [e["video_s"] for e in rows if e.get("video_s") is not None and e["periode"] in (3, 4)]
    if not first or not second or max(first) >= min(second):
        return None
    return (max(first) + min(second)) / 2



def job_halftime_from_match(match_halftime_s, offset_s, job_duration_s=None) -> float | None:
    """P2-185 : mi-temps exprimée dans le temps d'une vidéo de Tracking 3D rattachée à un match.

    Convention du rattachement (``services.tactics_link.timeline_alignment``) : instant match = instant de la tâche +
    décalage → instant tâche = mi-temps du match − décalage. None si la mi-temps ou le décalage est inconnu (jamais
    deviné), ou si l'instant obtenu tombe hors de la vidéo de la tâche."""
    if not isinstance(match_halftime_s, (int, float)) or not isinstance(offset_s, (int, float)):
        return None
    value = float(match_halftime_s) - float(offset_s)
    if value < 0:
        return None
    if isinstance(job_duration_s, (int, float)) and job_duration_s > 0 and value > float(job_duration_s):
        return None
    return round(value, 1)


def halftime_from_periods(bounds) -> float | None:
    """Instant vidéo de la mi-temps déduit des 4 périodes lues au tableau (même vidéo que le suivi) : milieu de la
    pause entre la fin de P2 et le début de P3. None si les 4 périodes ne sont pas toutes détectées (avec 2 ou 3
    fenêtres, rien ne prouve laquelle est P3) ou si elles se chevauchent."""
    try:
        rows = [(float(a), float(b)) for a, b in (bounds or [])]
    except (TypeError, ValueError):
        return None
    if len(rows) != 4 or any(b <= a for a, b in rows) or any(rows[i][1] > rows[i + 1][0] for i in range(3)):
        return None
    return (rows[1][1] + rows[2][0]) / 2


PART_TRACK_ID_STRIDE = 100000   # pistes de la partie n : n × 100000 + id (jamais reliées d'une partie à l'autre)
MIN_SEGMENT_S = 5.0


def part_segments(parts: list[dict] | None, start_s: float = 0.0, end_s: float | None = None) -> list[dict]:
    """Segments [début, fin) de la vidéo assemblée, un par partie du manifeste, coupés à la plage demandée.

    Chaque fichier d'origine peut avoir son propre cadrage (autre caméra, autre zoom) : une calibration par
    partie évite de projeter une partie avec la caméra d'une autre. Moins de deux parties = [] (vidéo unique).
    Les parties hors plage ou trop courtes (< 5 s) sont omises."""
    rows = []
    for i, part in enumerate(parts or []):
        try:
            off = float(part.get("offset") or 0.0)
            dur = float(part.get("duration") or 0.0)
        except (TypeError, ValueError, AttributeError):
            return []
        rows.append((int(part.get("index") or i + 1), off, off + dur))
    if len(rows) < 2:
        return []
    out = []
    for index, a, b in rows:
        lo, hi = max(a, float(start_s or 0.0)), b if end_s is None else min(b, float(end_s))
        if hi - lo >= MIN_SEGMENT_S:
            out.append({"partie": index, "debut_s": round(lo, 3), "fin_s": round(hi, 3)})
    return out


def parts_failure_message(failures: list[dict]) -> str:
    """P2-301 : aucune partie calibrable — une raison commune n'est écrite qu'une fois (« parties 1 et 2 : … ») au lieu
    d'être répétée par partie (message de 500+ caractères coupé au milieu d'un mot dans l'état du suivi)."""
    groups: dict[str, list] = {}
    for f in failures:
        groups.setdefault(str(f.get("raison") or "raison inconnue"), []).append(f.get("partie"))
    lines = []
    for reason, parts in groups.items():
        names = [str(p) for p in parts]
        label = (f"partie {names[0]}" if len(names) == 1
                 else "parties " + ", ".join(names[:-1]) + " et " + names[-1])
        lines.append(f"{label} : {reason}")
    return "aucune partie de la vidéo n'a pu être calibrée — " + " ; ".join(lines)


def clip_message(text: str, limit: int = 500) -> str:
    """Coupe un message d'état à ``limit`` caractères sur une fin de mot, avec « … » (jamais « Choisis »)."""
    text = str(text)
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:—-") + "…"


def _part_line(d: dict) -> str:
    span = f"{d['debut_s']:.0f}–{d['fin_s']:.0f} s"
    if d.get("statut") == "suivie":
        err = d.get("erreur_calibration_m")
        return f"Partie {d['partie']} : suivie ({span}" + (f", erreur {f'{err:.2f}'.replace('.', ',')} m)" if err is not None else ")")
    return f"Partie {d['partie']} : non mesurée ({span}) — {d.get('raison') or 'raison inconnue'}"


def _head_note(details: list[dict]) -> dict:
    """Correction de hauteur de tête : une ligne par partie suivie qui en a une (rien sinon)."""
    notes = [f"Partie {d['partie']} : {d['correction_hauteur_tete']}" for d in details
             if d.get("statut") == "suivie" and d.get("correction_hauteur_tete")]
    return {"correction_hauteur_tete": " · ".join(notes)} if notes else {}


def merge_segment_results(results: list[tuple[dict, dict]], failures: list[dict] | None = None) -> dict:
    """Fusionne les résultats ``analytics.pipeline.run`` de plusieurs parties (même vidéo assemblée, instants déjà
    globaux) : images concaténées, pistes renumérotées par partie (une joueuse n'est jamais reliée d'une partie à
    l'autre : pistes anonymes), qualité additionnée et détaillée par partie ; parties en échec listées.

    ``results`` : [(segment, résultat)] ; ``failures`` : [{"partie", "debut_s", "fin_s", "raison"}].
    L'équipe A reste le bonnet le plus foncé dans chaque partie (``analytics.teams``) : à vérifier si
    l'éclairage change beaucoup d'une partie à l'autre (dit dans la qualité)."""
    if not results:
        raise ValueError("Aucune partie de la vidéo n'a pu être suivie.")
    frames, tracks, details = [], {}, []
    q_sum = {"images": 0, "images_perdues": 0, "objets_fixes_retires": 0}
    sizes, seps, errs, players = [0, 0], [], [], 0.0
    for seg, res in sorted(results, key=lambda r: r[0]["debut_s"]):
        q = res.get("quality") or {}
        frames.extend(res.get("frames") or [])
        for tid, tr in (res.get("tracks") or {}).items():
            tracks[int(seg["partie"]) * PART_TRACK_ID_STRIDE + int(tid)] = tr
        for k in q_sum:
            q_sum[k] += int(q.get(k) or 0)
        for i, s in enumerate((q.get("tailles_clusters") or [])[:2]):
            sizes[i] += int(s)
        if q.get("separation_couleurs") is not None:
            seps.append(float(q["separation_couleurs"]))
        if q.get("erreur_calibration_m") is not None:
            errs.append(float(q["erreur_calibration_m"]))
        players += float(q.get("moy_joueuses_par_image") or 0.0) * len(res.get("frames") or [])
        details.append({"partie": seg["partie"], "debut_s": seg["debut_s"], "fin_s": seg["fin_s"], "statut": "suivie",
                        "images": int(q.get("images") or 0),
                        "erreur_calibration_m": q.get("erreur_calibration_m"),
                        "correction_hauteur_tete": q.get("correction_hauteur_tete")})
    for f in failures or []:
        details.append({**f, "statut": "non mesurée"})
    details.sort(key=lambda d: d["debut_s"])
    frames.sort(key=lambda f: f["t"])
    first = results[0][1]
    quality = dict(q_sum, erreur_calibration_m=max(errs) if errs else None,
                   separation_couleurs=min(seps) if seps else None, tailles_clusters=sizes,
                   moy_joueuses_par_image=players / len(frames) if frames else 0.0,
                   calibration_par_partie=" · ".join(_part_line(d) for d in details),
                   **_head_note(details),
                   parties_non_mesurees=len(failures or []),
                   equipes_entre_parties="bonnet le plus foncé = équipe A dans chaque partie (à vérifier si "
                                         "l'éclairage change)")
    return dict(pool=first.get("pool"), frames=frames, tracks=tracks, quality=quality, attack=first.get("attack"))
