import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
FONTS=["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
       "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf","/usr/share/fonts/opentype/inter/Inter-Bold.otf",
       "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
import os; FONTS=[f for f in FONTS if os.path.exists(f)]
def cap_sample(rng, num, size=64, real_bg=None):
    """vignette 64x64 : bonnet (disque) au centre, ~45 % de la largeur, numéro dessus ; num=None -> sans numéro"""
    S=256
    if real_bg is not None:
        img=cv2.resize(real_bg,(S,S),interpolation=cv2.INTER_CUBIC).astype(np.float32)
    else:
        img=np.zeros((S,S,3),np.float32); img[:]=(rng.uniform(120,190),rng.uniform(150,200),rng.uniform(40,100))
    dark=rng.random()<0.6
    capc=np.array([rng.uniform(35,80),rng.uniform(25,60),rng.uniform(20,50)]) if dark else np.array([rng.uniform(170,240)]*3)+rng.uniform(-15,15,3)
    digc=np.array([rng.uniform(200,250)]*3) if dark else np.array([rng.uniform(15,70)]*3)
    R=S*rng.uniform(0.2,0.26); cx,cy=S/2+rng.normal(0,S*0.03),S/2+rng.normal(0,S*0.03)
    ax=(int(R*rng.uniform(0.85,1.1)),int(R*rng.uniform(0.85,1.1)))
    if real_bg is not None:
        # bonnet réel : on garde l'image, couleur du chiffre selon la clarté du centre
        c0=img[int(S*0.4):int(S*0.6),int(S*0.4):int(S*0.6)].mean()
        dark=c0<130
        digc=np.array([rng.uniform(200,250)]*3) if dark else np.array([rng.uniform(15,70)]*3)
        cx,cy=S/2+rng.normal(0,S*0.02),S/2+rng.normal(0,S*0.02); ax=(int(R),int(R))
    else:
        cv2.ellipse(img,(int(cx),int(cy)),ax,rng.uniform(0,180),0,360,capc.tolist(),-1,cv2.LINE_AA)
    # liseré / sangle
    if real_bg is None and rng.random()<0.7:
        cv2.ellipse(img,(int(cx),int(cy+R*0.1)),(int(R*1.0),int(R*0.8)),rng.uniform(-40,40),rng.uniform(150,200),rng.uniform(330,390),
                    (rng.uniform(120,220),)*3 if dark else (40,40,40),int(rng.uniform(2,6)),cv2.LINE_AA)
    if num is not None:
        txt=str(num); f=ImageFont.truetype(FONTS[rng.integers(len(FONTS))], int(R*rng.uniform(1.2,1.75)))
        L=Image.new('L',(S,S),0); d=ImageDraw.Draw(L)
        bb=d.textbbox((0,0),txt,font=f); w,h=bb[2]-bb[0],bb[3]-bb[1]
        ox,oy=cx-w/2-bb[0]+rng.normal(0,R*0.25), cy-h/2-bb[1]+rng.normal(0,R*0.25)
        d.text((ox,oy),txt,fill=255,font=f)
        m=np.array(L,np.float32)/255
        # rotation + perspective (bonnet bombé, vu de côté)
        A=cv2.getRotationMatrix2D((cx,cy),rng.uniform(-45,45),1.0)
        m=cv2.warpAffine(m,A,(S,S))
        sx=rng.uniform(0.55,1.0)  # compression latérale (tête de profil)
        P=np.float32([[cx,cy],[cx+50,cy],[cx,cy+50]]); Q=np.float32([[cx,cy],[cx+50*sx,cy+rng.uniform(-10,10)],[cx+rng.uniform(-12,12),cy+50*rng.uniform(0.8,1.05)]])
        m=cv2.warpAffine(m,cv2.getAffineTransform(P,Q),(S,S))
        # limité au bonnet
        cm=np.zeros((S,S),np.float32); cv2.ellipse(cm,(int(cx),int(cy)),(int(ax[0]*1.05),int(ax[1]*1.05)),0,0,360,1,-1)
        m*=cm
        img=img*(1-m[...,None])+digc*m[...,None]
    # éclairage, occultation partielle (bras, eau)
    img*=rng.uniform(0.7,1.25)
    if rng.random()<0.25:
        x0=rng.integers(0,S); cv2.rectangle(img,(x0,0),(x0+rng.integers(20,60),S),(rng.uniform(120,200),rng.uniform(140,200),rng.uniform(60,160)),-1)
    img=np.clip(img,0,255).astype(np.uint8)
    # basse résolution réelle : rayon du bonnet 6 à 25 px dans la vidéo -> vignette 2,2 r ≈ 26 à 110 px
    low=int(rng.uniform(22,90)) if real_bg is None else int(rng.uniform(40,90))
    img=cv2.resize(img,(low,low),interpolation=cv2.INTER_AREA)
    if rng.random()<0.5: img=cv2.GaussianBlur(img,(0,0),rng.uniform(0.3,1.2))
    img=np.clip(img.astype(np.float32)+rng.normal(0,rng.uniform(2,10),img.shape),0,255).astype(np.uint8)
    ok,enc=cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,int(rng.uniform(40,90))]); img=cv2.imdecode(enc,1)
    return cv2.resize(img,(size,size),interpolation=cv2.INTER_CUBIC)
