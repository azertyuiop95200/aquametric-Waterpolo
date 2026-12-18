"""Illustrations du rapport tactique : reconstitutions 3D des séquences parlantes et cartographies.

- Séquences parlantes : pour chaque constat (système défensif dominant, formation offensive,
  supériorité, contre-attaque), la séquence la plus longue et la plus stable de la chronologie
  est rejouée en 3D (positions mesurées à 5 Hz, trajectoires, ballon si suivi). Visualiseur
  autonome en JavaScript (canvas 2D, projection perspective), sans dépendance ni connexion.
- Cartographies (SVG) : densité de placement en attaque placée et en défense (estimation par
  noyau gaussien, sigma 1 m), positions moyennes et dispersion par poste, carte des actions
  (passes, tirs, pertes), tendance de côté (gauche / axe / droite) des attaques placées.
"""
from __future__ import annotations

import json
import math
from html import escape as _esc
from collections import Counter, defaultdict

import numpy as np

TEAM_COLORS = ["#f2c94c", "#1f4e79"]     # bonnets clairs / foncés (ordre des équipes du rapport)
GK_COLOR = "#d62828"


# ----------------------------------------------------------------------------- séquences parlantes
def pick_key_sequences(result, max_n=6):
    """Choisit les séquences qui illustrent les constats : pour chaque équipe, le système défensif
    et la formation offensive dominants, puis supériorités et contre-attaques."""
    tl = result.get("chronologie") or []
    picks, used = [], {}

    def best(pred):
        cand = [(i, s) for i, s in enumerate(tl) if pred(s)]
        if not cand:
            return None
        i, s = max(cand, key=lambda x: x[1]["fin_s"] - x[1]["debut_s"])
        if i in used:                    # même séquence : elle illustre les deux constats
            return ("merge", used[i])
        used[i] = len(picks)
        return s

    def add(s, title, why):
        if s is None:
            return
        if isinstance(s, tuple):
            j = s[1]
            picks[j] = (picks[j][0], picks[j][1] + " · " + title, picks[j][2] + " " + why)
        else:
            picks.append((s, title, why))

    from .tactics import OBS_MIN_SAMPLE_S, _sample_s

    def short(r, key):
        # P1-221 : « dominant / la plus utilisée » ne s'écrit pas sur un échantillon de quelques secondes.
        sec = _sample_s(r, key)
        return f" Échantillon court ({sec:.0f} s analysées) : tendance non conclue." if sec is not None and sec < OBS_MIN_SAMPLE_S else ""

    for tm, r in result.get("equipes", {}).items():
        opp = [t for t in result["equipes"] if t != tm]
        if r.get("systemes_defensifs") and opp:
            sysname = r["systemes_defensifs"][0]["systeme"]
            add(best(lambda s, o=opp[0], sy=sysname: s["attaque"] == o and s["defense_adverse"] == sy),
                f"Défense de {tm} : {sysname}",
                f"Système défensif dominant de {tm} ({r['systemes_defensifs'][0]['part_pct']:.0f} % du temps d'attaque placée adverse analysé, supériorités comprises)."
                + short(r, "systemes_defensifs_duree_s"))
        if r.get("formations_offensives"):
            f = r["formations_offensives"][0]
            add(best(lambda s, f=f, tm=tm: s["attaque"] == tm and s["formation"] == f["formation"] and s["situation"] == f["situation"]),
                f"Attaque de {tm} : {f['formation']}",
                f"Formation offensive la plus utilisée par {tm} ({f['part_pct']:.0f} % du temps d'attaque placée analysé)."
                + short(r, "formations_offensives_duree_s"))
    for sit, title in (("supériorité (6c5)", "Supériorité numérique"), ("contre-attaque", "Contre-attaque")):
        s = best(lambda s, sit=sit: s["situation"] == sit)
        if s is not None and not isinstance(s, tuple):
            add(s, f"{title} de {s['attaque']}", f"{title} : placement des deux équipes et vitesse de projection.")
    picks.sort(key=lambda p: p[0]["debut_s"])
    return picks[:max_n]


def sequence_payload(viz, seg, pad_s=1.5, max_s=25.0):
    t0 = max(viz["times"][0], seg["debut_s"] - pad_s)
    t1 = min(viz["times"][-1], seg["fin_s"] + pad_s, t0 + max_s)
    idx = [i for i, t in enumerate(viz["times"]) if t0 <= t <= t1]
    frames, ball = [], []
    for i in idx:
        frames.append([[pid, round(x, 2), round(y, 2)] for pid, (x, y) in viz["pos"][i].items()])
        b = viz["ball"].get(round(viz["times"][i] * 5))
        ball.append([round(b[0], 2), round(b[1], 2)] if b and np.isfinite(b[0]) and 0 <= b[0] <= viz["L"] and 0 <= b[1] <= viz["W"] else None)
    pids = sorted({p for fr in frames for p, _, _ in fr})
    teams = viz["teams"]
    players = {str(p): {"l": viz["players"][p]["label"], "c": GK_COLOR if viz["players"][p]["gk"] else
                        TEAM_COLORS[teams.index(viz["players"][p]["team"]) % 2 if viz["players"][p]["team"] in teams else 0],
                        "t": viz["players"][p]["team"]} for p in pids if p in viz["players"]}
    return {"t": [round(viz["times"][i], 2) for i in idx], "f": frames, "b": ball, "p": players,
            "L": viz["L"], "W": viz["W"], "seg": seg}


VIEWER_JS = r"""
(function(){
function el(t,a,c){var e=document.createElement(t);for(var k in a)e.setAttribute(k,a[k]);if(c)e.textContent=c;return e;}
function Viewer(box,D){
  var cv=el('canvas',{width:880,height:440}),g=cv.getContext('2d');cv.style.width='100%';cv.style.borderRadius='10px';cv.style.background='#0d3b52';
  var bar=el('div',{'class':'v3d-bar'}),play=el('button',{},'▶'),sl=el('input',{type:'range',min:0,max:D.t.length-1,value:0}),
      tm=el('span',{'class':'v3d-t'}),sp=el('select');[['0.5','×0,5'],['1','×1'],['2','×2']].forEach(function(o){var op=el('option',{value:o[0]},o[1]);if(o[0]=='1')op.selected=true;sp.appendChild(op);});
  var views={'Tribune':[-1.57,0.55,34],'Dessus':[-1.57,1.45,30],'Derrière le but G':[3.14,0.35,22],'Derrière le but D':[0,0.35,22]},vb=el('span');
  Object.keys(views).forEach(function(k){var b=el('button',{},k);b.onclick=function(){cam=views[k].slice();draw();};vb.appendChild(b);});
  bar.appendChild(play);bar.appendChild(sl);bar.appendChild(tm);bar.appendChild(sp);bar.appendChild(vb);box.appendChild(cv);box.appendChild(bar);
  var cam=views['Tribune'].slice(),k=0,run=false,last=0,L=D.L,W=D.W,cx=L/2,cy=W/2;
  function P(x,y,z){var az=cam[0],el_=cam[1],r=cam[2];
    var ex=cx+r*Math.cos(el_)*Math.cos(az),ey=cy+r*Math.cos(el_)*Math.sin(az),ez=r*Math.sin(el_);
    var fx=cx-ex,fy=cy-ey,fz=0-ez,fn=Math.hypot(fx,fy,fz);fx/=fn;fy/=fn;fz/=fn;
    var rx=fy,ry=-fx,rz=0,rn=Math.hypot(rx,ry)||1;rx/=rn;ry/=rn;var ux=ry*fz-rz*fy,uy=rz*fx-rx*fz,uz=rx*fy-ry*fx;
    var dx=x-ex,dy=y-ey,dz=z-ez,zc=dx*fx+dy*fy+dz*fz;if(zc<0.3)return null;var f=cv.width*0.9;
    return [cv.width/2+f*(dx*rx+dy*ry+dz*rz)/zc, cv.height/2-f*(dx*ux+dy*uy+dz*uz)/zc, zc];}
  function line(a,b,col,w,dash){var p=P(a[0],a[1],a[2]||0),q=P(b[0],b[1],b[2]||0);if(!p||!q)return;g.strokeStyle=col;g.lineWidth=w||1;g.setLineDash(dash||[]);g.beginPath();g.moveTo(p[0],p[1]);g.lineTo(q[0],q[1]);g.stroke();g.setLineDash([]);}
  function poly(pts,col){var q=pts.map(function(a){return P(a[0],a[1],0);});if(q.some(function(x){return !x;}))return;g.fillStyle=col;g.beginPath();q.forEach(function(p,i){i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]);});g.closePath();g.fill();}
  function draw(){g.clearRect(0,0,cv.width,cv.height);
    poly([[-1,-1],[L+1,-1],[L+1,W+1],[-1,W+1]],'#1b6f8f');poly([[0,0],[L,0],[L,W],[0,W]],'#2a8fb3');
    [[0,'#fff'],[2,'#e63946'],[5,'#f4d35e'],[6,'#7bd389'],[L/2,'#fff'],[L-6,'#7bd389'],[L-5,'#f4d35e'],[L-2,'#e63946'],[L,'#fff']].forEach(function(a){line([a[0],0],[a[0],W],a[1],1.5,a[0]==L/2?[6,4]:[]);});
    line([0,0],[L,0],'#cfe',1);line([0,W],[L,W],'#cfe',1);
    [0,L].forEach(function(x){var y0=W/2-1.5,y1=W/2+1.5;line([x,y0,0],[x,y0,0.9],'#fff',3);line([x,y1,0],[x,y1,0.9],'#fff',3);line([x,y0,0.9],[x,y1,0.9],'#fff',3);});
    var fr=D.f[k],objs=[];
    fr.forEach(function(p){var pl=D.p[p[0]];if(!pl)return;
      var tr=[];for(var j=Math.max(0,k-10);j<=k;j++){D.f[j].forEach(function(q){if(q[0]==p[0])tr.push([q[1],q[2]]);});}
      for(var j=1;j<tr.length;j++)line(tr[j-1],tr[j],pl.c,2,[]);
      var s=P(p[1],p[2],0.25);if(s)objs.push([s,pl]);});
    var b=D.b[k];if(b){var s=P(b[0],b[1],0.15);if(s)objs.push([s,{c:'#ff5fa2',l:'',ball:1}]);}
    objs.sort(function(a,b){return b[0][2]-a[0][2];});
    objs.forEach(function(o){var s=o[0],pl=o[1],r=Math.max(3,(pl.ball?150:260)/s[2]);g.fillStyle=pl.c;g.strokeStyle='#081c27';g.lineWidth=1.5;g.beginPath();g.arc(s[0],s[1],r,0,6.283);g.fill();g.stroke();
      if(pl.l){g.fillStyle='#fff';g.font='11px system-ui';g.textAlign='center';g.fillText(pl.l,s[0],s[1]-r-3);}});
    var t=D.t[k],m=Math.floor(t/60),se=(t-60*m).toFixed(1);tm.textContent=m+':'+(se<10?'0':'')+se;sl.value=k;}
  function tick(ts){if(!run)return;if(ts-last>200/parseFloat(sp.value)){k=(k+1)%D.t.length;last=ts;draw();}requestAnimationFrame(tick);}
  play.onclick=function(){run=!run;play.textContent=run?'❚❚':'▶';if(run)requestAnimationFrame(tick);};
  sl.oninput=function(){k=+sl.value;draw();};
  var drag=null;cv.onmousedown=function(e){drag=[e.clientX,e.clientY];};window.addEventListener('mouseup',function(){drag=null;});
  cv.onmousemove=function(e){if(!drag)return;cam[0]-=(e.clientX-drag[0])*0.01;cam[1]=Math.min(1.5,Math.max(0.12,cam[1]+(e.clientY-drag[1])*0.01));drag=[e.clientX,e.clientY];draw();};
  cv.onwheel=function(e){e.preventDefault();cam[2]=Math.min(70,Math.max(10,cam[2]*(e.deltaY>0?1.1:0.9)));draw();};
  draw();}
document.querySelectorAll('[data-v3d]').forEach(function(b){Viewer(b,JSON.parse(document.getElementById(b.getAttribute('data-v3d')).textContent));});
})();
"""

VIEWER_CSS = (".v3d{margin:10px 0 22px}.v3d-bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:6px}"
              ".v3d-bar button{background:#e8eef4;border:0;border-radius:6px;padding:5px 9px;cursor:pointer;font-size:13px}"
              ".v3d-bar input[type=range]{flex:1;min-width:160px}.v3d-t{font-variant-numeric:tabular-nums;min-width:48px}"
              ".maps{display:flex;flex-wrap:wrap;gap:14px}.maps figure{margin:0;flex:1;min-width:300px}"
              ".maps figcaption{font-size:13px;color:#5b6b7a;margin-top:4px}")


def _json_in_script(data) -> str:
    """JSON sûr dans un bloc <script> : un nom saisi contenant « </script> » ne ferme pas le bloc (P1-621)."""
    return (json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026"))


def sequences_html(result, viz):
    out = []
    for n, (seg, title, why) in enumerate(pick_key_sequences(result)):
        data = sequence_payload(viz, seg)
        if len(data["t"]) < 5:
            continue
        m0, s0 = divmod(int(seg["debut_s"]), 60)
        m1, s1 = divmod(int(seg["fin_s"]), 60)
        sid = f"seq{n}"
        out.append(f'<h3>{_esc(str(title))} <span class="muted">({m0}:{s0:02d}–{m1}:{s1:02d})</span></h3><p>{_esc(str(why))} '
                   f'<span class="muted">Situation : {seg["situation"]}'
                   + (f' · formation : {seg["formation"]}' if seg.get("formation") else "")
                   + (f' · défense : {seg["defense_adverse"]}' if seg.get("defense_adverse") else "")
                   + '. Glisser pour tourner, molette pour zoomer.</span></p>'
                   f'<script type="application/json" id="{sid}">{_json_in_script(data)}</script>'
                   f'<div class="v3d" data-v3d="{sid}"></div>')
    return "".join(out)


# ----------------------------------------------------------------------------- cartographies
def _kde(points, xs, ys, sigma=1.0):
    if len(points) == 0:
        return np.zeros((len(ys), len(xs)))
    P = np.asarray(points, float)
    if len(P) > 4000:
        P = P[np.random.default_rng(0).choice(len(P), 4000, replace=False)]
    gx = np.exp(-((xs[None, :] - P[:, 0:1]) ** 2) / (2 * sigma ** 2))
    gy = np.exp(-((ys[None, :] - P[:, 1:2]) ** 2) / (2 * sigma ** 2))
    return gy.T @ gx


def _cmap(v, base):
    """Blanc -> couleur d'équipe -> foncé."""
    r0, g0, b0 = (int(base[i:i + 2], 16) for i in (1, 3, 5))
    if v < 0.6:
        a = v / 0.6
        return f"rgb({int(255 + (r0 - 255) * a)},{int(255 + (g0 - 255) * a)},{int(255 + (b0 - 255) * a)})"
    a = (v - 0.6) / 0.4
    return f"rgb({int(r0 * (1 - 0.55 * a))},{int(g0 * (1 - 0.55 * a))},{int(b0 * (1 - 0.55 * a))})"


def half_court_heatmap_svg(points_dy, color, title, roles=None, depth=12.5, half_w=10.0):
    """Demi-terrain vu de dessus, but en haut. points_dy : (d, y) dans le repère du but."""
    s, ox, oy = 15.0, 10, 22
    Wp, Hp = int(2 * half_w * s + 2 * ox), int(depth * s + oy + 14)
    xs = np.arange(-half_w + 0.25, half_w, 0.5)
    ds = np.arange(0.25, depth, 0.5)
    pts = np.asarray([(p[1], p[0]) for p in points_dy if p[0] <= depth], float) if len(points_dy) else np.zeros((0, 2))
    Z = _kde(pts, xs, ds)
    Z = Z / Z.max() if Z.max() > 0 else Z
    el = [f'<svg viewBox="0 0 {Wp} {Hp}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_esc(str(title))}">',
          f'<rect x="{ox}" y="{oy}" width="{2 * half_w * s}" height="{depth * s}" fill="#fff" stroke="#9fb3c2"/>']
    for i, d in enumerate(ds):
        for j, x in enumerate(xs):
            v = float(Z[i, j])
            if v > 0.04:
                el.append(f'<rect x="{ox + (x + half_w - 0.25) * s:.1f}" y="{oy + (d - 0.25) * s:.1f}" width="{0.5 * s + .3:.1f}" '
                          f'height="{0.5 * s + .3:.1f}" fill="{_cmap(v, color)}"/>')
    for dd, col, lab in ((2, "#e63946", "2 m"), (5, "#c9a227", "5 m"), (6, "#3a9d5d", "6 m")):
        el.append(f'<line x1="{ox}" y1="{oy + dd * s}" x2="{ox + 2 * half_w * s}" y2="{oy + dd * s}" stroke="{col}" stroke-dasharray="5 3"/>'
                  f'<text x="{ox + 3}" y="{oy + dd * s - 3}" font-size="10" fill="{col}">{lab}</text>')
    el.append(f'<rect x="{ox + (half_w - 1.5) * s}" y="{oy - 8}" width="{3 * s}" height="8" fill="#fff" stroke="#333"/>')
    el.append(f'<text x="{Wp / 2}" y="12" font-size="12" text-anchor="middle" fill="#14212e">{_esc(str(title))}</text>')
    for role, (m, sd) in (roles or {}).items():
        cx, cy = ox + (m[1] + half_w) * s, oy + m[0] * s
        el.append(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{max(4, sd[1] * s):.0f}" ry="{max(4, sd[0] * s):.0f}" fill="none" stroke="#14212e" stroke-dasharray="3 2"/>'
                  f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="4" fill="#14212e"/>'
                  f'<text x="{cx:.0f}" y="{cy + 15:.0f}" font-size="9.5" text-anchor="middle" fill="#14212e">{role}</text>')
    el.append("</svg>")
    return "".join(el)


def actions_map_svg(actions, L, W, title):
    """Terrain entier : passes (flèches), tirs (vers le but), pertes (croix)."""
    s, ox, oy = 18.0, 12, 22
    Wp, Hp = int(L * s + 2 * ox), int(W * s + oy + 12)
    X = lambda x: ox + x * s
    Y = lambda y: oy + (W - y) * s
    el = [f'<svg viewBox="0 0 {Wp} {Hp}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_esc(str(title))}">',
          '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0L10,5L0,10z" fill="#1f4e79"/></marker>'
          '<marker id="ars" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0L10,5L0,10z" fill="#d62828"/></marker></defs>',
          f'<rect x="{ox}" y="{oy}" width="{L * s}" height="{W * s}" fill="#e6f4f7" stroke="#9fb3c2"/>',
          f'<text x="{Wp / 2}" y="13" font-size="12" text-anchor="middle" fill="#14212e">{_esc(str(title))}</text>']
    for x, col in ((2, "#e63946"), (5, "#c9a227"), (L / 2, "#9fb3c2"), (L - 5, "#c9a227"), (L - 2, "#e63946")):
        el.append(f'<line x1="{X(x)}" y1="{oy}" x2="{X(x)}" y2="{oy + W * s}" stroke="{col}" stroke-dasharray="4 3"/>')
    for x in (0, L):
        el.append(f'<line x1="{X(x)}" y1="{Y(W / 2 - 1.5)}" x2="{X(x)}" y2="{Y(W / 2 + 1.5)}" stroke="#14212e" stroke-width="4"/>')
    for a in actions:
        if a["type"] == "passe" and a.get("to"):
            el.append(f'<line x1="{X(a["from"][0]):.0f}" y1="{Y(a["from"][1]):.0f}" x2="{X(a["to"][0]):.0f}" y2="{Y(a["to"][1]):.0f}" '
                      f'stroke="#1f4e79" stroke-opacity=".55" stroke-width="1.6" marker-end="url(#ar)"/>')
        elif a["type"] == "tir":
            gx = 0 if a.get("goal", 1) == 0 else L
            el.append(f'<line x1="{X(a["from"][0]):.0f}" y1="{Y(a["from"][1]):.0f}" x2="{X(gx):.0f}" y2="{Y(W / 2):.0f}" '
                      f'stroke="#d62828" stroke-width="2" marker-end="url(#ars)"/><circle cx="{X(a["from"][0]):.0f}" cy="{Y(a["from"][1]):.0f}" r="4" fill="#d62828"/>')
        elif a["type"].startswith("perte"):
            x, y = X(a["from"][0]), Y(a["from"][1])
            el.append(f'<path d="M{x - 4:.0f},{y - 4:.0f}L{x + 4:.0f},{y + 4:.0f}M{x - 4:.0f},{y + 4:.0f}L{x + 4:.0f},{y - 4:.0f}" stroke="#7a4b00" stroke-width="2"/>')
    el.append(f'<text x="{ox}" y="{Hp - 1}" font-size="10" fill="#5b6b7a">flèches bleues : passes · rouges : tirs · croix : pertes</text></svg>')
    return "".join(el)


def side_bar_svg(shares, color, title):
    """Tendance de côté des attaques placées (gauche / axe / droite, vue de l'attaquante)."""
    w, h = 300, 54
    el = [f'<svg viewBox="0 0 {w} {h}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_esc(str(title))}">',
          f'<text x="0" y="12" font-size="12" fill="#14212e">{_esc(str(title))}</text>']
    x = 0.0
    for name in ("gauche", "axe", "droite"):
        v = shares.get(name, 0.0)
        el.append(f'<rect x="{x:.1f}" y="18" width="{3 * v:.1f}" height="20" fill="{color}" opacity="{0.55 + 0.15 * ["gauche", "axe", "droite"].index(name)}"/>')
        if v >= 8:
            el.append(f'<text x="{x + 1.5 * v:.1f}" y="32" font-size="11" text-anchor="middle" fill="#081c27">{name} {v:.0f} %</text>')
        x += 3 * v
    el.append("</svg>")
    return "".join(el)


def build_maps(viz, result):
    """Calcule les données des cartes à partir des images analysées."""
    teams, L, W = viz["teams"], viz["L"], viz["W"]
    att_pts, def_pts, role_pos, side = defaultdict(list), defaultdict(list), defaultdict(lambda: defaultdict(list)), defaultdict(Counter)
    for p in viz["valid"]:
        if p["situation"] not in ("attaque placée", "supériorité (6c5)"):
            continue
        A = [a for _, a in p["A"] if a[0] <= 12.5]
        D = [d for _, d in p["D"] if d[0] <= 12.5]
        att_pts[p["att"]].extend(A)
        if p["def"]:
            def_pts[p["def"]].extend(D)
        if p["situation"] == "attaque placée" and p.get("roles"):
            for role, a in p["roles"].items():
                role_pos[p["att"]][role].append(a)
        if p.get("ball_dy") is not None:
            ym = float(p["ball_dy"][1])
            side[p["att"]]["gauche" if ym < -2.5 else ("droite" if ym > 2.5 else "axe")] += 1
    maps = {}
    for i, tm in enumerate(teams):
        col = TEAM_COLORS[i % 2]
        roles = {r: (np.mean(v, 0), np.std(v, 0)) for r, v in role_pos[tm].items() if len(v) >= 5}
        tot = sum(side[tm].values())
        maps[tm] = {
            "attaque": half_court_heatmap_svg(att_pts[tm], col, f"{tm} : placement en attaque placée", roles) if att_pts[tm] else "",
            "defense": half_court_heatmap_svg(def_pts[tm], col, f"{tm} : placement défensif (attaque adverse placée)") if def_pts[tm] else "",
            "cote": side_bar_svg({k: 100 * v / tot for k, v in side[tm].items()}, col, f"{tm} : côté du ballon en attaque placée") if tot else "",
            "actions": actions_map_svg(viz["actions"].get(tm, []), L, W, f"{tm} : actions détectées") if viz["actions"].get(tm) else "",
            "cote_pct": {k: round(100 * v / tot, 1) for k, v in side[tm].items()} if tot else {},
        }
    return maps


def maps_html(maps):
    out = []
    for tm, m in maps.items():
        figs = [f for f in (m["attaque"], m["defense"]) if f]
        if not figs and not m["actions"]:
            continue
        out.append(f"<h3>{_esc(str(tm))}</h3><div class='maps'>")
        if m["attaque"]:
            out.append(f"<figure>{m['attaque']}<figcaption>Densité de présence des attaquantes (but attaqué en haut). Points et ellipses : "
                       "position moyenne et dispersion (± 1 écart-type) de chaque poste.</figcaption></figure>")
        if m["defense"]:
            out.append(f"<figure>{m['defense']}<figcaption>Densité de présence des défenseuses quand l'adversaire attaque placé "
                       "(but défendu en haut). Une tache resserrée devant le but signale une zone ; des taches éparses suivant les "
                       "attaquantes signalent le pressing.</figcaption></figure>")
        out.append("</div>")
        if m["cote"]:
            out.append(f"<div style='max-width:420px'>{m['cote']}</div>")
        if m["actions"]:
            out.append(f"<figure style='margin:8px 0'>{m['actions']}</figure>")
    return "".join(out)
