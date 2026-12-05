"""Contexte spatial des tirs : position des joueuses à l'instant du tir, options alternatives
(partenaires plus proches du but et libres), vue 3D isométrique.

Nécessite des tirs codés avec `video_s` ET une position (x, y) — un tir non localisé est ignoré, la tireuse
n'étant pas identifiable parmi des pistes anonymes — et un suivi vidéo calibré (positions en mètres).
Les options sont des pistes de relecture pour le staff, pas un jugement automatique du choix.
"""
from math import hypot

FREE_M = 2.0          # partenaire « libre » : adversaire la plus proche à plus de 2 m
MAX_DT = 0.5          # écart maximal entre l'instant du tir et l'image suivie (s)


def _goal_for(team, attack, period):
    goal = attack.get(team, 'droite' if team == 'A' else 'gauche')
    if period in (3, 4):                     # changement de côté à la mi-temps
        goal = 'gauche' if goal == 'droite' else 'droite'
    return goal


def _to_pool(x, y, goal, pool):
    """Repère du but attaqué (x = distance au but) -> repère bassin."""
    return (x, y) if goal == 'gauche' else (pool.length - x, pool.width - y)


def snapshots(events, frames, pool, attack, limit=8):
    if not frames:
        return []
    times = [f['t'] for f in frames]
    out = []
    for e in events:
        if e['type'] != 'tir' or e.get('video_s') is None:
            continue
        i = min(range(len(times)), key=lambda k: abs(times[k] - e['video_s']))
        if abs(times[i] - e['video_s']) > MAX_DT:
            continue
        fr = frames[i]
        goal = _goal_for(e['equipe'], attack, e['periode'])
        mates = [p for p in fr['players'] if p['team'] == e['equipe'] and not p.get('gk')]
        opps = [p for p in fr['players'] if p['team'] != e['equipe']]
        if not mates:
            continue
        if e['x'] is None or e['y'] is None:
            # P1-91 : tir non localisé au codage — la tireuse n'est pas identifiable parmi des pistes anonymes ;
            # prendre la joueuse la plus avancée serait une supposition affichée comme une mesure.
            continue
        cands = [_to_pool(e['x'], e['y'], goal, pool), _to_pool(e['x'], pool.width - e['y'], goal, pool)]
        shooter = min(mates, key=lambda p: min(hypot(p['x'] - c[0], p['y'] - c[1]) for c in cands))
        d0 = pool.distance_to_goal(shooter['x'], shooter['y'], goal)
        if abs(d0 - pool.distance_to_goal(e['x'], e['y'], 'gauche')) > 4.0:
            continue                         # suivi et codage incohérents à cet instant : on n'affiche pas

        field_opps = [o for o in opps if not o.get('gk')]

        def space(p):
            # P1-109 : sans adversaire de champ suivie à cet instant, l'espace n'est PAS mesurable (avant : 99 m, et
            # toute partenaire avancée devenait une « option libre »).
            return min(hypot(p['x'] - o['x'], p['y'] - o['y']) for o in field_opps) if field_opps else None
        options = []
        for p in mates:
            if p is shooter or not field_opps:
                continue
            d = pool.distance_to_goal(p['x'], p['y'], goal)
            if d < d0 - 0.5 and d <= 7.0 and space(p) > FREE_M:
                options.append(dict(x=p['x'], y=p['y'], distance_but=d, espace=space(p)))
        options.sort(key=lambda o: o['distance_but'])
        out.append(dict(event=e, goal=goal, players=fr['players'], shooter=shooter, distance_tir=d0,
                        espace_tireuse=space(shooter), options=options[:3], adversaires_suivies=bool(field_opps)))
        if len(out) >= limit:
            break
    return out


def summary(snaps):
    if not snaps:
        return None
    with_opt = [s for s in snaps if s['options']]
    missed = [s for s in with_opt if s['event']['issue'] != 'but']
    spaces = [s['espace_tireuse'] for s in snaps if s.get('espace_tireuse') is not None]
    return dict(tirs_contextualises=len(snaps), tirs_avec_option=len(with_opt), tirs_rates_avec_option=len(missed),
                tirs_sans_adversaire=len(snaps) - len(spaces),
                espace_moyen_tireuse=sum(spaces) / len(spaces) if spaces else None)


def iso_svg(snap, pool, w=520):
    """Vue 3D isométrique du bassin à l'instant du tir (SVG)."""
    import math
    a = math.radians(28)
    s = w / (pool.length * math.cos(a) + pool.width * math.cos(a)) * 0.98

    def P(x, y, z=0.0):
        X = (x - y) * math.cos(a) * s + pool.width * math.cos(a) * s
        Y = (x + y) * math.sin(a) * s - z * s * 1.2 + 20
        return X, Y
    h = (pool.length + pool.width) * math.sin(a) * s + 40
    corners = [P(0, 0), P(pool.length, 0), P(pool.length, pool.width), P(0, pool.width)]
    out = [f'<svg viewBox="0 0 {w} {h:.0f}" width="100%" role="img" aria-label="Vue 3D au moment du tir">',
           '<polygon points="' + ' '.join(f'{x:.1f},{y:.1f}' for x, y in corners) + '" fill="var(--water)" stroke="var(--line)"/>']
    for d, col in ((2, '#ec4647'), (5, '#f2a600'), (6, '#0aac23')):
        for x in (d, pool.length - d):
            (x1, y1), (x2, y2) = P(x, 0), P(x, pool.width)
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-dasharray="4 3" stroke-width="1"/>')
    for gx in (0, pool.length):                         # cages (0,9 m de haut, 3 m de large)
        b1, b2 = P(gx, pool.width / 2 - 1.5), P(gx, pool.width / 2 + 1.5)
        t1, t2 = P(gx, pool.width / 2 - 1.5, .9), P(gx, pool.width / 2 + 1.5, .9)
        out.append(f'<polyline points="{b1[0]:.1f},{b1[1]:.1f} {t1[0]:.1f},{t1[1]:.1f} {t2[0]:.1f},{t2[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}" fill="none" stroke="var(--text)" stroke-width="2"/>')
    team = snap['event']['equipe']
    gx = 0 if snap['goal'] == 'gauche' else pool.length
    gp = P(gx, pool.width / 2, .45)
    sp = P(snap['shooter']['x'], snap['shooter']['y'], .3)
    out.append(f'<line x1="{sp[0]:.1f}" y1="{sp[1]:.1f}" x2="{gp[0]:.1f}" y2="{gp[1]:.1f}" stroke="var(--{team})" stroke-width="2"/>')
    for o in snap['options']:
        op = P(o['x'], o['y'], .3)
        out.append(f'<line x1="{sp[0]:.1f}" y1="{sp[1]:.1f}" x2="{op[0]:.1f}" y2="{op[1]:.1f}" stroke="var(--{team})" stroke-width="1.5" stroke-dasharray="5 4"/>')
    for p in sorted(snap['players'], key=lambda p: p['x'] + p['y']):
        base = P(p['x'], p['y']); top = P(p['x'], p['y'], .3)
        is_shooter = p is snap['shooter']
        r = 6 if is_shooter else 4.5
        out.append(f'<line x1="{base[0]:.1f}" y1="{base[1]:.1f}" x2="{top[0]:.1f}" y2="{top[1]:.1f}" stroke="var(--{p["team"]})" stroke-width="2"/>'
                   f'<circle cx="{top[0]:.1f}" cy="{top[1]:.1f}" r="{r}" fill="var(--{p["team"]})" stroke="var(--surface)" stroke-width="{2 if is_shooter else 1}">'
                   f'<title>{"Tireuse" if is_shooter else ("Gardienne" if p.get("gk") else "Joueuse")} — équipe {p["team"]}</title></circle>')
    out.append('</svg>')
    return ''.join(out)
