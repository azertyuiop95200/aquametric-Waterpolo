"""Banc du bandeau de score (P1-812, P1-824) : 13 présentations × 2 fonds (eau, public qui défile) × 2 polices, vérité connue.

Usage : cd source && python scripts/bench_scoreboard_styles.py [mid two right bottom noplate stack wide
shot shotbox logos frper small light]
Moteur : AQUAMETRIC_OCR_BACKEND=rapidocr (celui du site : `uv pip install --no-deps rapidocr-onnxruntime==1.4.4`, Python
≤ 3.12) ou tesseract (défaut). BENCH_NOMS=1 : noms des deux équipes connus, comme dans une vraie analyse.
BENCH_LARGEUR=1280 ou 1920 : image agrandie (les défauts P1-826 n'apparaissaient qu'en 1080p).
Imprime, sur 10 images par cas, les lectures justes (q période, c chrono, s score) et les lectures FAUSSES."""
import sys,cv2,numpy as np; sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import services.vision_baseline as vb, services.scoreboard_ocr as so
from PIL import Image,ImageDraw,ImageFont
import glob
R=np.random.default_rng(3); FN=[f for f in glob.glob('/usr/share/fonts/**/*.ttf',recursive=True) if 'Bold' in f and ('DejaVuSans-Bold' in f or 'LiberationSans-Bold.' in f)][:2]
print(FN)
crowd=cv2.GaussianBlur(R.integers(0,255,(200,5000,3)).astype(np.uint8),(5,5),0)
water=[R.integers(-12,13,(540,960,1)).astype(np.int16) for _ in range(4)]
def st(i): return 1+i//10, (479-37*(i%10)-i), i//5, i//7
def put(d,x,y,t,sz,col,f): d.text((x,y),t,font=ImageFont.truetype(FN[f],sz),fill=col); return x+d.textlength(t,font=ImageFont.truetype(FN[f],sz))
def frame(i,style,bg,f=0):
    img=np.zeros((540,960,3),np.int16); img[:]=(170,120,40); img=np.clip(img+water[i%4],0,255).astype(np.uint8)
    if bg=='crowd': o=(i*137)%3900; img[:200]=crowd[:,o:o+960]; img[430:]=crowd[:110,o:o+960]
    im=Image.fromarray(img[:,:,::-1]); d=ImageDraw.Draw(im); q,c,a,b=st(i); ck=f"{c//60}:{c%60:02d}"
    W=(255,255,255); K=(15,20,40); Y=(255,220,0)
    if style=='mid': d.rectangle((250,15,710,60),fill=K); put(d,262,22,f"ROUEN  {a}",26,W,f); put(d,420,22,f"Q{q} {ck}",26,Y,f); put(d,580,22,f"{b}  NICE",26,W,f)
    if style=='two': d.rectangle((20,15,250,90),fill=K); put(d,30,20,f"ROU {a}",26,W,f); put(d,30,54,f"NIC {b}",26,W,f); put(d,140,38,f"Q{q} {ck}",24,Y,f)
    if style=='right': d.rectangle((590,15,945,55),fill=K); put(d,600,20,f"Q{q} {ck}",24,Y,f); put(d,730,20,f"ROU {a} - {b} NIC",24,W,f)
    if style=='bottom': d.rectangle((60,480,620,520),fill=K); put(d,70,485,f"ROUEN {a} - {b} NICE",26,W,f); put(d,440,485,f"Q{q} {ck}",26,W,f)
    if style=='noplate': put(d,30,20,f"ROUEN {a} - {b} NICE   Q{q} {ck}",28,W,f)
    if style=='stack': d.rectangle((20,15,330,95),fill=K); put(d,30,20,f"ROUEN {a} - {b} NICE",26,W,f); put(d,110,56,f"Q{q}  {ck}",26,Y,f)
    if style=='wide': d.rectangle((0,0,960,40),fill=K); put(d,20,5,f"ROUEN",26,W,f); put(d,200,5,f"{a} - {b}",26,W,f); put(d,340,5,"NICE",26,W,f); put(d,820,5,f"Q{q} {ck}",26,Y,f)
    sh=str(29-i%28)
    if style=='shot': d.rectangle((20,15,560,55),fill=K); put(d,30,20,f"ROU {a} - {b} NIC",26,W,f); put(d,300,20,f"Q{q} {ck}",26,Y,f); put(d,500,20,sh,26,(255,80,80),f)
    if style=='shotbox': d.rectangle((20,15,450,55),fill=K); d.rectangle((455,15,510,55),fill=(200,30,30)); put(d,30,20,f"ROU {a} - {b} NIC",26,W,f); put(d,300,20,f"Q{q} {ck}",26,Y,f); put(d,465,20,sh,26,W,f)
    if style=='logos': d.rectangle((20,15,560,65),fill=K); d.ellipse((25,20,65,60),fill=(200,30,40)); d.ellipse((515,20,555,60),fill=(30,160,60)); put(d,75,25,f"ROU {a}",26,W,f); put(d,410,25,f"{b} NIC",26,W,f); put(d,225,25,f"Q{q} {ck}",26,Y,f)
    if style=='frper': d.rectangle((20,15,620,55),fill=K); put(d,30,20,f"ROUEN {a} - {b} NICE",26,W,f); put(d,370,20,f"{q}{'er' if q==1 else 'e'} QT  {ck}",26,Y,f)
    if style=='small': d.rectangle((20,15,300,42),fill=K); put(d,28,19,f"ROU {a} - {b} NIC  Q{q} {ck}",16,W,f)
    if style=='light': d.rectangle((250,15,710,60),fill=(240,240,240)); put(d,262,22,f"ROUEN  {a}",26,K,f); put(d,420,22,f"Q{q} {ck}",26,(180,0,0),f); put(d,580,22,f"{b}  NICE",26,K,f)
    return np.array(im)[:,:,::-1].copy()
def big(im):
    w=int(os.environ.get('BENCH_LARGEUR','960')); return im if w==960 else cv2.resize(im,(w,w*9//16),interpolation=cv2.INTER_CUBIC)
class Cap:
    def __init__(s,f): s.f=f
    def set(s,*a): pass
    def read(s): return True,s.f
import os
os.environ.setdefault('AQUAMETRIC_OCR_BACKEND','tesseract')
names=so.known_team_names('Rouen','Nice') if os.environ.get('BENCH_NOMS') else so.known_team_names('','')
names.__enter__()
for style in sys.argv[1:] or ['mid','two','right','bottom','noplate','stack','wide','shot','shotbox','logos','frper','small','light']:
  for bg in('water','crowd'):
    for f in range(len(FN)):
      F=[cv2.imdecode(cv2.imencode('.jpg',big(frame(i,style,bg,f)),[1,80])[1],1) for i in range(30)]
      cand=[c.__dict__ if hasattr(c,'__dict__') else c._asdict() for c in vb._scoreboard_candidates(F)]
      ok=dict(q=0,c=0,s=0); bad=dict(q=0,c=0,s=0); ex=[]
      for i in range(0,30,3):
        o=so.read_frame_observation(Cap(F[i]),i,cand); q,c,a,b=st(i)
        got=(None,None,None) if o is None else (o.period,o.clock_seconds,(o.home_score,o.away_score) if o.home_score is not None else None)
        for k,g,w in zip('qcs',got,(q,c,(a,b))):
            if g==w: ok[k]+=1
            elif g is not None: bad[k]+=1; ex.append((k,g,w,o.raw_text))
      print(style,bg,f,'ok',ok,'FAUX',bad,[ (c['name'],*[round(c[k]*m) for k,m in zip('xywh',(960,540,960,540))]) for c in cand[:1]],ex[:2])
