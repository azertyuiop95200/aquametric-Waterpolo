"""v4 : Q2 étiqueté + vignettes « renfort » (identité donnée par l'utilisatrice, propagée sur le morceau sûr).
Test : toutes les vignettes Q1 étiquetées par Claude (quart-temps jamais vu). Comparaison avec v1 (Q2 seul)."""
import sys; sys.path.insert(0,'/tmp/num')
import numpy as np, json, time
from cnn import CNN
import cnn_exp_data as D
CL=D.CL; xi=CL.index('x')
Y10=np.load('/tmp/num/Y10_sorted.npy'); z=np.load('/tmp/num/b10_sorted.npz'); X10=z['X'][:len(Y10)]
k=Y10!='?'; X10,Y10=X10[k],Y10[k]
y10=np.array([xi if v=='x' else CL.index(v[1:]) for v in Y10])
R=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job11.npz'); XR=R['X']; yR=np.array([CL.index(str(int(m[4]))) for m in R['meta']])
import sys as _s; _s.path.insert(0,'/home/claude/aquametric-waterpolo/source')
from tracking3d import num_cnn as _nc
_rd=_nc.Reader.load('/tmp/num/lecteur_numeros_v2.npz'); _P=_rd.proba(list(XR)); _ok=(_P.argmax(1)==yR)&(_P.max(1)>=0.5) | (R['meta'][:,3]>=16)
print('renfort lisibles',_ok.sum(),'/',len(_ok),flush=True); XR,yR=XR[_ok],yR[_ok]
import cv2
def _load(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X=R['X']; X96=R['X96']; m=R['meta']; I=R['info']
    hsv=np.array([cv2.cvtColor(x,cv2.COLOR_BGR2HSV) for x in X96[:, 15:60, 30:66]]); dark=(hsv[...,2]<70).mean((1,2))
    ok=(m[:,3]>=16)&np.where(I[:,0]=='A',dark<0.1,dark>0.08)
    return X[ok],np.array([CL.index(str(int(v))) for v in m[ok,4]])
X12,y12=_load(12); print('Q3 renfort retenues',len(y12),flush=True)
exec(open('/tmp/lab/labels.py').read())
_R12=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job12.npz')['X']
_ix=[i for i in range(len(_R12)) if L.get((12,i),'?')!='?']
XC=_R12[_ix]; yC=np.array([CL.index(L[(12,i)]) for i in _ix]); print('Q3 propres',len(yC),flush=True)
X12w=X12; y12w=y12
rng=np.random.default_rng(3)
RX,Ry=[],[]
for im,yy in list(zip(D.X,D.ylab))+[(255-im,yy) for im,yy in zip(D.X,D.ylab) if yy!=xi]:
    for _ in range(12 if yy!=xi else 3): RX.append(D.prep(D.aug(im,rng))*(1 if rng.random()<0.5 else -1)); Ry.append(yy)
for im,yy in list(zip(XC,yC))+[(255-im,yy) for im,yy in zip(XC,yC) if yy!=xi]:   # v11 : Q3 étiquetées à la main (Claude)
    for _ in range(16 if yy!=xi else 3): RX.append(D.prep(D.aug(im,rng))*(1 if rng.random()<0.5 else -1)); Ry.append(yy)
for im,yy in zip(XR,yR):
    for _ in range(3 if len(RX)>-1 else 2): RX.append(D.prep(D.aug(im,rng))*(1 if rng.random()<0.5 else -1)); Ry.append(yy)
Xtr=np.concatenate([D.SP,np.array(RX)[:,None]]).astype(np.float32); ytr=np.concatenate([D.Sy,np.array(Ry)])
print('apprentissage',len(Xtr),flush=True)
import os
net=CNN(len(CL)); t=time.time(); ep0=0
if os.path.exists('/tmp/num/v11_ckpt.npz'):
    ck=dict(np.load('/tmp/num/v11_ckpt.npz')); ep0=int(ck.pop('_ep'))+1
    for k in net.p: net.p[k]=ck[k]; net.m[k]=ck['m_'+k]; net.v[k]=ck['v_'+k]
    net.t=int(ck['_t'])
    rng=np.random.default_rng(100+ep0); print('reprise epoque',ep0,flush=True)
for ep in range(ep0,14):
    perm=rng.permutation(len(Xtr)); lr=1e-3 if ep<9 else 3e-4
    for b in range(0,len(perm),64):
        idx=perm[b:b+64]; net.step(Xtr[idx],ytr[idx],lr=lr)
    print(ep,round(time.time()-t),flush=True)
    np.savez('/tmp/num/v11_ckpt.npz',_ep=ep,_t=net.t,**net.p,**{'m_'+k:v for k,v in net.m.items()},**{'v_'+k:v for k,v in net.v.items()})
np.savez('/tmp/num/v11_net.npz',**net.p)
P=net.proba(np.array([D.prep(im) for im in X10])[:,None].astype(np.float32))
pred,conf=P.argmax(1),P.max(1); leg=y10!=xi
np.savez('/tmp/num/v11_q1pred.npz',pred=pred,conf=conf,y=y10)
for th in (0.5,0.7,0.9):
    give=(pred!=xi)&(conf>=th)
    print('v11',th,'lisibles lus justes',round(100*np.mean((pred==y10)[leg]&give[leg]),1),'precision',round(100*np.mean((pred==y10)[give]),1),give.sum(),'illisibles->numero',round(100*np.mean(give[~leg]),1),flush=True)

R=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job13.npz'); X13=R['X']; y13=np.array([CL.index(str(int(v))) for v in R['meta'][:,4]])
P=net.proba(np.array([D.prep(im) for im in X13])[:,None].astype(np.float32)); pr,cf=P.argmax(1),P.max(1)
np.savez('/tmp/num/v11_q4pred.npz',pred=pr,conf=cf,y=y13)
for th in (0.7,0.9):
    g=(pr!=xi)&(cf>=th); print('v11 Q4',th,'numeros donnes',g.sum(),'justes',int((pr==y13)[g].sum()),'precision',round(100*np.mean((pr==y13)[g]),1),flush=True)
