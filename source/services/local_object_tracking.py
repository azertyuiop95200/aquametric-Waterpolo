"""CPU baseline, water-polo image candidates, not an identity/event detector."""
from collections import defaultdict
from math import hypot, isfinite
import cv2
import numpy as np

VERSION='local-colour-tracklets-v1'

def detect(frame, max_ball=12, max_heads=24):
    if not isinstance(frame,np.ndarray) or frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8:
        raise ValueError('Image BGR uint8 requise.')
    h,w=frame.shape[:2]
    if not 128<=h<=2160 or not 128<=w<=3840:raise ValueError('Dimensions non prises en charge.')
    hsv=cv2.cvtColor(frame,cv2.COLOR_BGR2HSV)
    water=cv2.inRange(hsv,(65,30,40),(135,255,255))
    skin=cv2.bitwise_or(cv2.inRange(hsv,(0,45,65),(25,255,255)),cv2.inRange(hsv,(165,45,65),(179,255,255)))
    pink=cv2.inRange(hsv,(158,35,75),(179,255,255))
    dark=cv2.inRange(hsv,(0,0,0),(179,255,90))
    light=cv2.inRange(hsv,(0,0,130),(179,85,255))
    # P1-644 : bord des visages désaturé par la compression (chrominance sous-échantillonnée) retiré du masque clair :
    # il reliait deux bonnets blancs et leurs visages (paire perdue) et décalait le centre d'un bonnet blanc de 3 px.
    light=cv2.bitwise_and(light,cv2.bitwise_not(cv2.bitwise_and(cv2.dilate(skin,np.ones((3,3),np.uint8)),cv2.inRange(hsv,(0,25,0),(179,255,255)))))
    red=cv2.bitwise_or(cv2.inRange(hsv,(0,100,65),(9,255,255)),cv2.inRange(hsv,(170,100,65),(179,255,255)))
    scale=h/720.; result=[]
    def region_ratio(mask,x,y,r):
        x,y,r=int(x),int(y),max(3,int(r));roi=mask[max(0,y-r):min(h,y+r+1),max(0,x-r):min(w,x+r+1)]
        return float(np.mean(roi>0)) if roi.size else 0.
    pending_light=None
    work=[('ball_candidate',pink,''),('cap_dark',dark,''),('cap_light',light,''),('cap_red',red,'')]
    while work:
        cls,mask,tag=work.pop(0);start=len(result)
        n,labels,stats,centres=cv2.connectedComponentsWithStats(mask,connectivity=8)
        blobs=[];kept_comps=set();split_comps=set()
        for i in range(1,n):
            blob=(*map(int,stats[i]),*map(float,centres[i]))
            parts=[blob] if cls=='ball_candidate' else _split_touching_caps(labels,i,blob,scale,skin,.65 if tag else .75,.99 if tag else .9)
            if len(parts)>1:split_comps.add(i)
            blobs.extend((*b,(cls+tag,i) if len(parts)>1 else None,i) for b in parts)
        for x,y,bw,bh,a,cx,cy,split,comp in blobs:
            ball=cls=='ball_candidate'
            if not ((5 if ball else 12)*scale**2<=a<=(600 if ball else 1250)*scale**2 and 2*scale<=bw<= (35 if ball else 52)*scale and 2*scale<=bh<=(35 if ball else 52)*scale):continue
            ratio=bw/bh;fill=a/(bw*bh)
            if not .48<=ratio<=2.1 or fill<.30:continue
            if not .025*w<cx<.98*w or not .095*h<cy<.97*h:continue
            r=max(bw,bh);wr=region_ratio(water,cx,cy,max(22*scale,r*1.6));sr=region_ratio(skin,cx,cy,max(18*scale,r*1.4))
            # P2-307 : visage cherché aussi juste SOUS le bonnet, en proportion de sa taille (un bonnet lointain de
            # 3-4 px de rayon a un visage de quelques px : noyé dans la fenêtre fixe de 18 px, il était rejeté).
            sb=int(np.count_nonzero(skin[int(cy):min(h,int(cy+2*r)+1),max(0,int(cx-r)):min(w,int(cx+r)+1)]))
            if wr<(.24 if ball else .27) or (not ball and sr<.045 and sb<.3*a):continue
            shape=min(ratio,1/ratio)*fill
            score=.50*shape+.35*wr+.15*(min(a/(120*scale**2),1) if ball else min(sr/.18,1))
            kept_comps.add(comp)
            result.append(dict(kind='ball' if ball else 'head',colour=cls,x=round(cx/w,6),y=round(cy/h,6),bbox=[round(x/w,6),round(y/h,6),round((x+bw)/w,6),round((y+bh)/h,6)],ranking_score=round(score,6),status='candidate',_split=split,_comp=comp if cls=='cap_light' and not tag else None))
        if cls=='cap_light' and not tag:
            # P1-644 : deux bonnets CLAIRS l'un derrière l'autre, image compressée (JPEG/H.264 qualité 70-85) : le liseré
            # clair autour des visages (chrominance sous-échantillonnée) reliait les deux bonnets et le visage de devant
            # en une seule forme, trop grande pour trouver un visage autour : 0 bonnet sur 2. Seconde chance, UNIQUEMENT
            # pour les formes claires qui n'ont donné AUCUN bonnet : on retire les pixels clairs collés à la peau (le
            # liseré) et on refait les composantes. Une forme déjà acceptée n'est jamais retraitée (pas de doublon, cas
            # sans compression inchangés).
            # Seconde chance aussi pour une forme acceptée comme UN bonnet alors qu'elle est allongée (≥ 1,3) et n'a pas
            # été coupée. Dans les deux cas, la seconde chance ne sert qu'à COUPER une forme allongée en deux bonnets :
            # elle ne retient que DEUX bonnets ou plus trouvés dans la même forme (coupée, ou séparée une fois le liseré
            # retiré) ; une tache claire rejetée ne devient pas un bonnet en perdant son bord.
            longs={c for c in range(1,n) if c not in split_comps and max(stats[c][2],stats[c][3])>=1.2*min(stats[c][2],stats[c][3])}
            if longs:
                rim=cv2.dilate(skin,np.ones((3,3),np.uint8))>0
                retry=np.isin(labels,list(longs))&(mask>0)&~rim
                # P1-1411 : sous JPEG 50-60, un liseré clair d'un ou deux pixels, désaturé (S < 25 : non retiré avec le
                # liseré de peau), fait le tour des visages et relie encore les deux bonnets. Ouverture 3×3 du masque de la
                # seconde chance, SEULEMENT pour une forme PLUS HAUTE QUE LARGE (deux joueuses l'une derrière l'autre) de la
                # taille d'une paire de bonnets (largeur ≥ 16 px en 720p, au plus 110 px et 2 600 px² : la limite de
                # `_split_touching_caps`) ; une forme couchée (ellipse claire 2:1 sous JPEG 60 coupée en deux à l'essai), plus
                # petite (bonnets de 6 px de rayon) ou très grande (plage, bande de flotteurs) garde son masque tel quel.
                kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3))
                for c in longs:
                    bw0,bh0,a0=int(stats[c][2]),int(stats[c][3]),int(stats[c][4])
                    if bh0<=bw0 or bw0<16*scale or bh0>110*scale or a0>2600*scale**2:continue
                    x0,y0=int(stats[c][0]),int(stats[c][1])
                    sub=retry[y0:y0+bh0,x0:x0+bw0];own=labels[y0:y0+bh0,x0:x0+bw0]==c
                    opened=cv2.morphologyEx((sub&own).astype(np.uint8),cv2.MORPH_OPEN,kernel)>0
                    sub[own]=opened[own]
                if retry.any():
                    pending_light=(labels,longs,stats,centres)
                    work.append(('cap_light',retry.astype(np.uint8)*255,'_rim'))
        if tag=='_rim' and pending_light:
            labels0,longs,stats0,centres0=pending_light
            new=[];drop_old=set()
            for c in longs:
                inside=[q for q in result[start:] if _comp_under(labels0,q,w,h)==c]
                if len(inside)>=2:drop_old.add(c);new.extend(inside)
            # P1-1411 : un bout du liseré clair sous le visage de devant, rejeté jusque-là comme bord de menton de la
            # grande forme (P1-639), restait un 3e « bonnet » une fois la forme remplacée par deux bonnets plus petits :
            # les morceaux que la forme d'origine expliquait comme liseré de menton sont retirés avec elle.
            def rim_of_old(q):
                if q.get('colour')!='cap_light':return False
                x0,y0,x1,y1=q['bbox'];qa=(x1-x0)*w*(y1-y0)*h
                for c in drop_old:
                    bw,bh=int(stats0[c][2]),int(stats0[c][3]);cx,cy=map(float,centres0[c]);r=max(bw,bh)/2
                    if 0<q['y']*h-cy<=2.2*r and abs(q['x']*w-cx)<=1.3*r and qa<.6*bw*bh:return True
                return False
            result[:]=[q for q in result[:start] if q.get('_comp') not in drop_old and not rim_of_old(q)]+new
    out=[]
    for kind,limit in [('ball',max_ball),('head',max_heads)]:
        kept=[]
        for p in sorted((p for p in result if p['kind']==kind),key=lambda p:-p['ranking_score']):
            if any(_same_object(p,q,kind,w,h,scale) for q in kept):continue
            kept.append(p)
            if len(kept)>=limit:break
        if kind=='head':kept=_drop_chin_rims(kept,w,h)
        out.extend({k:v for k,v in p.items() if k not in ('_split','_comp')} for p in kept)
    return out

def _comp_under(labels,q,w,h):
    """P1-1411 : forme d'origine d'un bonnet trouvé par la seconde chance = composante la plus présente dans sa boîte. Sous
    JPEG 50-60, le CENTRE du bonnet de derrière tombe souvent dans un trou du masque clair (comme le trou d'un numéro) :
    lu au seul centre, la paire était jetée."""
    x0,y0,x1,y1=q['bbox'];roi=labels[max(0,int(y0*h)):min(h,int(round(y1*h))),max(0,int(x0*w)):min(w,int(round(x1*w)))]
    v=roi[roi>0]
    return int(np.bincount(v).argmax()) if v.size else 0

def _split_touching_caps(labels,i,blob,scale,skin=None,cover=.75,col=.9):
    """P1-643 : deux bonnets de MÊME couleur qui se touchent (coéquipières l'une derrière l'autre, à moins de ~2 rayons
    à l'image : ~0,6-0,9 m dans la profondeur) formaient UNE seule composante connexe, donc un seul bonnet au centre
    des deux : 1 joueuse perdue (banc synthétique : 5 joueuses sur 6 par image, distance de l'équipe -20 %). Une
    composante allongée (≥ 1,3 fois plus haute que large ou l'inverse) dont la carte de distance a DEUX sommets distants
    d'au moins 1,2 rayon et séparés par un col (≤ 0,9 × le plus petit sommet : deux disques, pas une ellipse dont la
    crête n'a qu'un sommet ; le liseré clair de compression autour des visages comble en partie le col) est coupée en
    deux bonnets. Un
    bonnet rond (même troué par son numéro, trous bouchés) n'est jamais coupé. Les deux morceaux restent des
    candidats soumis aux mêmes contrôles (eau, visage) que tout bonnet. Sommets de moins de 3 px (720p) ignorés : un
    numéro foncé (trait du « 7 ») n'est pas une paire de bonnets. Les deux disques doivent expliquer la forme (≥ 75 %
    de recouvrement dans les deux sens) : une bande de flotteurs ou une structure hors bassin n'est pas coupée. Aucun
    des deux disques ne doit contenir de peau (> 15 %) : un bonnet et le liseré clair autour de son visage ne font
    pas deux bonnets."""
    x,y,bw,bh,a,cx,cy=blob
    if max(bw,bh)<1.3*min(bw,bh) or min(bw,bh)<4*scale:return [blob]
    # P1-695 : deux bonnets qui se touchent tiennent dans 2 bonnets au plus grand (≤ 52 px de côté et ≤ 1 250 px²
    # chacun, 720p) : une forme plus grande (plage, mur, bande de flotteurs) n'est jamais une paire de bonnets. Sans ce
    # garde-fou, ses milliers de crêtes étaient comparées deux à deux : 96 % du temps de suivi (2,6 s par image 720p).
    if max(bw,bh)>110*scale or a>2600*scale**2:return [blob]
    roi=(labels[y:y+bh,x:x+bw]==i).astype(np.uint8)
    # Trous bouchés seulement s'ils sont petits (≤ 1/4 : numéro du bonnet) : un grand trou est un visage entouré d'un liseré
    # clair (compression), qui ne doit pas devenir un 2e disque plein.
    contours,hier=cv2.findContours(roi,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_NONE)
    filled=roi.copy()
    for c,hh in zip(contours,hier[0]):
        if hh[3]>=0 and cv2.contourArea(c)<.25*a:cv2.drawContours(filled,[c],-1,1,-1)
    dt=cv2.distanceTransform(np.pad(filled,1),cv2.DIST_L2,5)[1:-1,1:-1]
    peaks=np.argwhere((dt>=cv2.dilate(dt,np.ones((3,3),np.uint8)))&(dt>=2))
    if len(peaks)<2:return [blob]
    peaks=sorted(peaks,key=lambda p:-dt[p[0],p[1]])
    p1=peaks[0];r1=float(dt[p1[0],p1[1]])
    for p2 in peaks[1:]:
        r2=float(dt[p2[0],p2[1]]);sep=hypot(*(p1-p2))
        if sep<max(3.,1.2*r2) or r2<max(.6*r1,3*scale):continue
        m=max(2,int(sep*2))
        line=[dt[int(round(p1[0]+(p2[0]-p1[0])*k/m)),int(round(p1[1]+(p2[1]-p1[1])*k/m))] for k in range(m+1)]
        if min(line)>(col if bh>bw else .9)*r2:continue
        discs=np.zeros_like(filled)
        for (py,px),r in [(p1,r1),(p2,r2)]:cv2.circle(discs,(int(px),int(py)),int(round(r)),1,-1)
        both=float(np.count_nonzero(discs&filled))
        if both<cover*np.count_nonzero(filled) or both<.75*np.count_nonzero(discs):return [blob]
        if skin is not None:
            sk=skin[y:y+bh,x:x+bw]>0
            for (py,px),r in [(p1,r1),(p2,r2)]:
                one=np.zeros_like(filled);cv2.circle(one,(int(px),int(py)),int(round(r)),1,-1)
                if np.count_nonzero(sk&(one>0))>.15*np.count_nonzero(one):return [blob]
        out=[]
        for (py,px),r in [(p1,r1),(p2,r2)]:
            R=int(round(r));d=int(round(2*r))
            out.append((x+int(px)-R,y+int(py)-R,d,d,int(round(np.pi*r*r)),float(x+px),float(y+py)))
        return out
    return [blob]

def _same_object(p,q,kind,w,h,scale):
    """Doublon à supprimer ? Ballon : < 9 px (720p). Bonnets de MÊME couleur : < 17 px, sauf les deux bonnets issus
    d'une même composante coupée par `_split_touching_caps` (P1-643), jamais refusionnés. (Un seuil en rayons au lieu
    de 17 px a été essayé : le bord clair sous le visage, séparé du bonnet, redevenait une 2e tête : +0,5 fausse tête
    par image sur le banc P2-307.) P1-642 : deux bonnets de
    couleurs DIFFÉRENTES (foncé / clair / rouge) à moins de 17 px étaient aussi fusionnés : l'adversaire collée à la
    pointe (défenseuse à ~0,6 m derrière l'attaquante, cas courant) disparaissait du suivi pendant tout le marquage
    (banc synthétique : 1 joueuse sur 6 jamais vue, distance de son équipe -23 %). Couleurs différentes = même objet
    seulement si un centre tombe DANS l'autre bonnet (numéro foncé sur bonnet clair, bonnet rouge sombre vu foncé), ou
    si le candidat (moins bien classé) est SOUS le bonnet retenu : bord clair du menton/visage sous un bonnet foncé
    (même joueuse, banc P2-307). Seul un bonnet AU-DESSUS (plus loin, en partie caché par celui de devant) est gardé."""
    d=hypot((p['x']-q['x'])*w,(p['y']-q['y'])*h)
    if kind=='ball':return d<9*scale
    if d>=17*scale:return False
    def radius(o):
        x0,y0,x1,y1=o['bbox'];return max((x1-x0)*w,(y1-y0)*h)/2
    if p['_split'] is not None and p['_split']==q['_split']:return False
    if p['colour']==q['colour']:
        # P1-657 : deux coéquipières CÔTE À CÔTE (même profondeur, ~0,5 m d'écart, côté lointain : bonnets de 5-7 px de
        # rayon à 11-16 px) n'étaient plus qu'une. Deux bonnets distincts seulement s'ils sont à la même hauteur (< ½
        # rayon : un bord de visage ou une protection d'oreille est plus bas), de tailles voisines (même profondeur) et
        # assez écartés pour ne pas se recouvrir (≥ 1,7 rayon) ; tout autre cas reste fusionné comme avant.
        rp,rq=radius(p),radius(q);big=max(rp,rq)
        return not (min(rp,rq)>=.6*big and d>=1.7*big and (abs(p['y']-q['y'])*h<.5*big or abs(p['x']-q['x'])*w>=1.4*big))
    # P1-645 : « SOUS » = au moins un demi-rayon plus bas. Deux bonnets côte à côte à la même hauteur (défenseuse à
    # ~0,5 m sur le côté de l'attaquante, côté lointain du bassin : 13-17 px) n'étaient plus qu'un seul.
    return d<max(radius(p),radius(q)) or (p['y']-q['y'])*h>=.5*radius(q)

def _drop_chin_rims(heads,w,h):
    """P1-639 : le bord clair sous un visage (menton/épaules, désaturé par la compression) formait un 2e « bonnet »
    ~2 rayons SOUS un vrai bonnet (décalé jusqu'à 1,3 rayon : largeur du visage) : 1 joueuse comptée 2 fois, d'une
    couleur d'équipe souvent fausse (bloc, marquage, surnombre faussés). Retiré seulement s'il est plus PETIT que le
    bonnet au-dessus de lui : une joueuse plus proche de la caméra (donc plus bas dans l'image) a un bonnet plus grand
    que celle qui est derrière, et reste comptée."""
    def geom(p):
        x0,y0,x1,y1=p['bbox'];bw,bh=(x1-x0)*w,(y1-y0)*h
        return p['x']*w,p['y']*h,max(bw,bh)/2,bw*bh
    def same_split(p,q):return p.get('_split') is not None and p.get('_split')==q.get('_split')
    g=[geom(p) for p in heads];drop=set()
    for i,(x,y,r,a) in enumerate(g):
        for j,(qx,qy,qr,qa) in enumerate(g):
            if same_split(heads[i],heads[j]):continue
            if i!=j and 0<y-qy<=2.2*qr and abs(x-qx)<=1.3*qr and a<.6*qa:drop.add(i);break
    return [p for i,p in enumerate(heads) if i not in drop]

class Tracker:
    """Mutual-nearest detection association. No bridging across missed samples/cuts.
    Track IDs are local anonymous hypotheses, not athlete identities.
    """
    def __init__(self,max_gap=.24,ambiguity_px=6):
        if not isfinite(max_gap) or not 0<max_gap<=1 or not isfinite(ambiguity_px) or ambiguity_px<0:raise ValueError('Paramètres invalides.')
        self.max_gap=max_gap;self.ambiguity_px=ambiguity_px;self.tracks={};self.active={};self.last=None;self.shape=None;self.next_id=1;self.resets=0
    def step(self,second,shape,detections,cut=False):
        if not isinstance(second,(int,float)) or not isfinite(second) or second<0 or (self.last is not None and second<=self.last):raise ValueError('Temps strictement croissants requis.')
        h,w=shape[:2];dt=None if self.last is None else second-self.last
        if cut or self.shape!= (h,w) or (dt is not None and dt>self.max_gap):
            self.active={};self.resets+=int(self.last is not None)
        ds=list(detections)
        for d in ds:
            if d.get('kind') not in {'ball','head'} or not all(isinstance(d.get(k),(float,int)) and isfinite(d[k]) and 0<=d[k]<=1 for k in ('x','y')):raise ValueError('Détection invalide.')
        ids=list(self.active);pairs=defaultdict(list);reverse=defaultdict(list)
        for i in ids:
            p=self.active[i]
            for j,d in enumerate(ds):
                if p['kind']!=d['kind']:continue
                if p['kind']=='head' and p['colour']!=d['colour']:continue
                dist=hypot((p['x']-d['x'])*w,(p['y']-d['y'])*h)
                gate=(14+1600*dt if d['kind']=='ball' else 12+340*dt)*h/720 if dt is not None else 0
                if dist<=gate:pairs[i].append((dist,j));reverse[j].append((dist,i))
        matched={}
        def unambiguous(vals):return len(vals)==1 or (len(vals)>1 and vals[1][0]-vals[0][0]>self.ambiguity_px*h/720)
        for i,vals in pairs.items():
            vals.sort();dist,j=vals[0];rev=sorted(reverse[j])
            if unambiguous(vals) and unambiguous(rev) and rev[0][1]==i:matched[j]=i
        active={};rows=[]
        for j,d in enumerate(ds):
            i=matched.get(j)
            if i is None:
                i=self.next_id;self.next_id+=1;self.tracks[i]=dict(id=i,kind=d['kind'],colour=d['colour'],identity_verified=False,points=[])
            p=dict(second=round(float(second),6),x=d['x'],y=d['y']);self.tracks[i]['points'].append(p);active[i]=d;rows.append(dict(d,track_id=i))
        self.active=active;self.last=second;self.shape=(h,w)
        return rows
    def summary(self):
        out=list(self.tracks.values())
        return dict(engine=VERSION,tracks=out,tracklets_total=len(out),tracklets_at_least_3=sum(len(x['points'])>=3 for x in out),resets=self.resets,coordinate_system='image_normalized',identity_verified=False,camera_compensated=False,metrics_validated=False)


def scan(frames):
    """Iterable of (source-local second, BGR image), chronological, caller-bound."""
    tr=Tracker();results=[];prev=None
    for t,f in frames:
        tiny=cv2.resize(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),(160,90))
        cut=prev is not None and float(cv2.absdiff(prev,tiny).mean())>45
        rows=tr.step(t,f.shape,detect(f),cut=cut)
        results.append(dict(second=round(float(t),6),scene_reset=bool(cut),detections=rows));prev=tiny
    return dict(tr.summary(),frames=results,note='Propositions couleur et pistes anonymes. Scores de tri non probabilistes. Aucun événement ou temps de jeu confirmé.')
