import sys; sys.path.insert(0,'/tmp/num')
import numpy as np, cv2, time
from cnn import CNN
from sklearn.model_selection import GroupKFold
CL=[str(i) for i in range(1,15)]+['x']
def prep(img,size=32,crop=0.7):
    h=img.shape[0]; c=int(h*(1-crop)/2); g=cv2.cvtColor(img[c:h-c,c:h-c],cv2.COLOR_BGR2GRAY)
    g=cv2.resize(g,(size,size),interpolation=cv2.INTER_AREA).astype(np.float32)
    if np.median(g[size//4:3*size//4,size//4:3*size//4])>130: g=255-g
    return (g-g.mean())/(g.std()+1e-3)
def aug(img,rng):
    S=img.shape[0]; A=cv2.getRotationMatrix2D((S/2+rng.normal(0,2),S/2+rng.normal(0,2)),rng.uniform(-30,30),rng.uniform(0.85,1.15))
    A[:,2]+=rng.normal(0,2,2)
    out=cv2.warpAffine(img,A,(S,S),borderMode=cv2.BORDER_REFLECT)
    if rng.random()<0.4: out=cv2.GaussianBlur(out,(0,0),rng.uniform(0.3,1.0))
    out=np.clip(out.astype(np.float32)*rng.uniform(0.8,1.2)+rng.normal(0,4,out.shape),0,255).astype(np.uint8)
    return out
z=np.load('/mnt/user-data/uploads/app/_donnees/numeros_job11.npz',allow_pickle=True); X,M=z['X'],z['meta']
Y=np.load('/tmp/num/Y.npy',allow_pickle=True)
z2=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job11.npz'); Y2=np.load('/tmp/num/p/Y2.npy',allow_pickle=True); k2=Y2!='?'
X=np.concatenate([X,z2['X'][k2]]); M=np.concatenate([M,z2['meta'][k2]]); Y=np.concatenate([Y,Y2[k2]])
ylab=np.array([CL.index('x' if v=='x' else str(int(''.join(ch for ch in v if ch.isdigit())))) for v in Y])
S=[np.load(f'/tmp/num/syn_{k}.npz') for k in (1,2)]
SX=np.concatenate([s['X'] for s in S]); Sy=np.array([CL.index(v) for v in np.concatenate([s['y'] for s in S])])
SP=np.array([prep(im) for im in SX])[:,None]
groups=np.array([int(m[0])//600 for m in M])
rng=np.random.default_rng(0)
nf=int(sys.argv[1]) if len(sys.argv)>1 else 5
pred=np.full(len(X),-1); conf=np.zeros(len(X))
for fold,(tr,te) in enumerate(GroupKFold(4).split(X,ylab,groups)):
    if fold>=nf: break
    RX,Ry=[],[]
    for i in tr:
        k=20 if ylab[i]!=CL.index('x') else 3
        for _ in range(k): RX.append(prep(aug(X[i],rng))); Ry.append(ylab[i])
    Xtr=np.concatenate([SP,np.array(RX)[:,None]]).astype(np.float32); ytr=np.concatenate([Sy,np.array(Ry)])
    net=CNN(len(CL)); t=time.time()
    for ep in range(14):
        perm=rng.permutation(len(Xtr)); L=[]
        lr=1e-3 if ep<9 else 3e-4
        for b in range(0,len(perm),64):
            idx=perm[b:b+64]; L.append(net.step(Xtr[idx],ytr[idx],lr=lr))
        print(fold,ep,round(float(np.mean(L)),3),round(time.time()-t),flush=True)
    P=net.proba(np.array([prep(X[i]) for i in te])[:,None].astype(np.float32))
    pred[te]=P.argmax(1); conf[te]=P.max(1)
    np.savez(f'/tmp/num/cnn_fold{fold}.npz',**net.p)
done=pred>=0; xi=CL.index('x'); leg=(ylab!=xi)&done; ill=(ylab==xi)&done
for th in (0.5,0.7,0.9):
    give=(pred!=xi)&(conf>=th)&done
    print(f"th {th}: lisibles lus justes {100*np.mean((pred==ylab)[leg]&give[leg]):.1f}% | précision {100*np.mean((pred==ylab)[give]):.1f}% ({give.sum()}) | illisibles -> numéro {100*np.mean(give[ill]):.1f}%")
np.savez('/tmp/num/cnn_cv.npz',pred=pred,conf=conf,ylab=ylab)
