"""Lecteur final : Q2 (3 412 vignettes) + Q1 (étiquettes de Claude), confusion issue des validations croisées."""
import sys; sys.path.insert(0,'/tmp/num')
import numpy as np, json, time
from cnn import CNN
import cnn_exp_data as D
CL=D.CL; xi=CL.index('x'); TH=0.7
Y10=np.load('/tmp/num/Y10_sorted.npy'); z=np.load('/tmp/num/b10_sorted.npz'); X10=z['X'][:len(Y10)]
k=Y10!='?'; X10,Y10=X10[k],Y10[k]
y10=np.array([xi if v=='x' else CL.index(v[1:]) for v in Y10])
cv=np.load('/tmp/num/cnn_cv.npz'); q=np.load('/tmp/num/q1cv_q1.npz')
pred=np.concatenate([cv['pred'],q['pred']]); conf=np.concatenate([cv['conf'],q['conf']]); y=np.concatenate([cv['ylab'],q['y']])
hard=np.where(conf>=TH,pred,xi)
K=len(CL); C=np.ones((K,K))*0.5
for a,b in zip(y,hard): C[a,b]+=1
C/=C.sum(1,keepdims=True)
rng=np.random.default_rng(2)
RX,Ry=[],[]
for im,yy in list(zip(D.X,D.ylab))+list(zip(X10,y10))*2:
    for _ in range(20 if yy!=xi else 3): RX.append(D.prep(D.aug(im,rng))); Ry.append(yy)
Xtr=np.concatenate([D.SP,np.array(RX)[:,None]]).astype(np.float32); ytr=np.concatenate([D.Sy,np.array(Ry)])
net=CNN(K); t=time.time()
for ep in range(14):
    perm=rng.permutation(len(Xtr)); lr=1e-3 if ep<9 else 3e-4
    for b in range(0,len(perm),64):
        idx=perm[b:b+64]; net.step(Xtr[idx],ytr[idx],lr=lr)
    print(ep,round(time.time()-t),flush=True)
qq=q['y']; qh=np.where(q['conf']>=TH,q['pred'],xi); leg=qq!=xi; give=qh!=xi
mes={"apprentissage":"Q2 (3 412 vignettes) + Q1 (%d vignettes étiquetées par Claude)"%len(y10),"seuil":TH,
     "test":"Q1, blocs de 30 s non vus à l'apprentissage",
     "lisibles_lus_justes_pct":round(100*float(np.mean((qh==qq)[leg])),1),
     "precision_quand_numero_pct":round(100*float(np.mean((qh==qq)[give])),1),
     "illisibles_pris_pour_numero_pct":round(100*float(np.mean(give[~leg])),1)}
meta={"classes":CL,"lam":0.25,"seuil":TH,"marge":2.0,"mesures":mes}
np.savez('/tmp/num/lecteur_numeros_v2.npz',C=C,meta=np.array(json.dumps(meta)),**{k:v.astype(np.float32) for k,v in net.p.items()})
print(json.dumps(mes,ensure_ascii=False))
