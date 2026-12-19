"""Lecteur réentraîné avec les vignettes Q1 étiquetées : test sur la moitié de Q1 non vue (2 plis)."""
import sys; sys.path.insert(0,'/tmp/num')
import numpy as np, json, time
from cnn import CNN
import cnn_exp_data as D
CL=D.CL; xi=CL.index('x')
Y10=np.load('/tmp/num/Y10_sorted.npy'); z=np.load('/tmp/num/b10_sorted.npz'); X10=z['X'][:len(Y10)]; M10=z['meta'][:len(Y10)]
k=Y10!='?'; X10,Y10,M10=X10[k],Y10[k],M10[k]
y10=np.array([xi if v=='x' else CL.index(v[1:]) for v in Y10])
fold=(M10[:,0]//1800).astype(int)%2         # blocs de 30 s alternés
rng=np.random.default_rng(1)
def build(Xs,ys):
    RX,Ry=[],[]
    for im,y in zip(Xs,ys):
        for _ in range(20 if y!=xi else 3): RX.append(D.prep(D.aug(im,rng))); Ry.append(y)
    return np.array(RX)[:,None],np.array(Ry)
base_X,base_y=build(D.X,D.ylab)
res={}
mode=sys.argv[1] if len(sys.argv)>1 else 'q1'
for f in (0,1):
    tr=fold!=f; te=fold==f
    if mode=='q1':
        ax,ay=build(X10[tr],y10[tr])
        Xtr=np.concatenate([D.SP,base_X,ax,ax]).astype(np.float32); ytr=np.concatenate([D.Sy,base_y,ay,ay])
    else:
        Xtr=np.concatenate([D.SP,base_X]).astype(np.float32); ytr=np.concatenate([D.Sy,base_y])
    net=CNN(len(CL)); t=time.time()
    for ep in range(14):
        perm=rng.permutation(len(Xtr)); lr=1e-3 if ep<9 else 3e-4
        for b in range(0,len(perm),64):
            idx=perm[b:b+64]; net.step(Xtr[idx],ytr[idx],lr=lr)
        print(mode,f,ep,round(time.time()-t),flush=True)
    P=net.proba(np.array([D.prep(im) for im in X10[te]])[:,None].astype(np.float32))
    res[f]=(np.flatnonzero(te),P)
    np.savez(f'/tmp/num/q1net_{mode}_{f}.npz',**net.p)
pred=np.zeros(len(y10),int); conf=np.zeros(len(y10))
for f,(ii,P) in res.items(): pred[ii]=P.argmax(1); conf[ii]=P.max(1)
np.savez(f'/tmp/num/q1cv_{mode}.npz',pred=pred,conf=conf,y=y10)
leg=y10!=xi
for th in (0.5,0.7,0.9):
    give=(pred!=xi)&(conf>=th)
    print(mode,th,'lisibles lus justes',round(100*np.mean((pred==y10)[leg]&give[leg]),1),'precision',round(100*np.mean((pred==y10)[give]),1),give.sum(),'illisibles->numero',round(100*np.mean(give[~leg]),1),flush=True)
