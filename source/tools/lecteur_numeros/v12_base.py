"""v12 : affinage du lecteur v11 avec les vignettes du P4 (étiquettes propres relues à la main), validation croisée
par tranches de temps du P4 (on ne teste jamais sur une tranche vue à l'apprentissage)."""
import sys, time, numpy as np, cv2
sys.path.insert(0,'/home/claude/nuit21'); sys.path.insert(0,'/home/claude/aquametric-waterpolo/source')
from cnn import CNN
from tracking3d import num_cnn as nc
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/etiquettes_q3_q4_claude.py').read())
CL=[str(i) for i in range(1,15)]+['x']; xi=14
V11='/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros.npz'
def aug(img,rng):
    S=img.shape[0]; A=cv2.getRotationMatrix2D((S/2+rng.normal(0,2),S/2+rng.normal(0,2)),rng.uniform(-30,30),rng.uniform(0.85,1.15))
    A[:,2]+=rng.normal(0,2,2); out=cv2.warpAffine(img,A,(S,S),borderMode=cv2.BORDER_REFLECT)
    if rng.random()<0.4: out=cv2.GaussianBlur(out,(0,0),rng.uniform(0.3,1.0))
    return np.clip(out.astype(np.float32)*rng.uniform(0.8,1.2)+rng.normal(0,4,out.shape),0,255).astype(np.uint8)
def clean(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    idx=[i for i in range(len(X)) if L.get((j,i),'?')!='?']
    return X[idx],np.array([CL.index(L[(j,i)]) for i in idx]),M[idx,0]
X3,y3,_=clean(12); X4,y4,f4=clean(13)
def init():
    z=np.load(V11); n=CNN(15)
    for k in n.p: n.p[k]=z[k].astype(np.float32)
    return n
def prepx(X): return np.array([nc.prep(im) for im in X],np.float32)[:,None]
def build(Xs,ys,rng,kn=12,kx=3):
    RX,Ry=[],[]
    for X,y in zip(Xs,ys):
        for im,yy in zip(X,y):
            for _ in range(kn if yy!=xi else kx): RX.append(nc.prep(aug(im,rng))); Ry.append(yy)
    return np.array(RX,np.float32)[:,None],np.array(Ry)
def train(net,Xtr,ytr,ep=6,lr=3e-4,rng=None):
    for e in range(ep):
        perm=rng.permutation(len(Xtr))
        for b in range(0,len(perm),64):
            idx=perm[b:b+64]; net.step(Xtr[idx],ytr[idx],lr=lr if e<ep-2 else lr/3)
    return net
def score(P,y,th=0.7):
    leg=y!=xi; p,c=P.argmax(1),P.max(1); g=(p!=xi)&(c>=th)
    return ((p==y)&g)[leg].sum(), leg.sum(), (p==y)[g].sum(), g.sum(), g[~leg].sum(), (~leg).sum()
if __name__=='__main__':
    kn=int(sys.argv[1]) if len(sys.argv)>1 else 12; ep=int(sys.argv[2]) if len(sys.argv)>2 else 6
    groups=(f4//6000).astype(int); ug=np.unique(groups); folds=np.array_split(ug,4)
    tot={'v11':np.zeros(6),'v12':np.zeros(6)}; rng=np.random.default_rng(0); t=time.time()
    R11=nc.Reader.load(V11); perm=[R11.classes.index(c) for c in CL]
    for k,fg in enumerate(folds):
        te=np.isin(groups,fg); tr=~te
        Xtr,ytr=build([X3,X4[tr]],[y3,y4[tr]],rng,kn=kn)
        net=train(init(),Xtr,ytr,ep=ep,rng=rng)
        P12=net.proba(prepx(X4[te])); P11=R11.proba(list(X4[te]))[:,perm]
        tot['v12']+=score(P12,y4[te]); tot['v11']+=score(P11,y4[te])
        print('pli',k,'test',te.sum(),'appr',len(ytr),round(time.time()-t),'s',flush=True)
    for nm,s in tot.items():
        print(f"{nm}: lisibles lus justes {100*s[0]/s[1]:.1f}% ({int(s[0])}/{int(s[1])}) | précision {100*s[2]/max(s[3],1):.1f}% ({int(s[3])}) | illisibles→numéro {100*s[4]/s[5]:.1f}%")
