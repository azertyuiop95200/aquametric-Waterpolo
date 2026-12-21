import sys, time, numpy as np, cv2
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
from q2set import q2
exec(open('/home/claude/nuit21/q1_labels.py').read()); exec(open('/home/claude/nuit21/q1b_labels.py').read())
z=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job10.npz')
p1=np.load('/home/claude/nuit21/q1_pick.npy'); p2=np.load('/home/claude/nuit21/q1_pick2.npy')
X1=np.concatenate([z['X'][p1[sorted(Q1)]],z['X'][p2[sorted(Q1B)]]]); y1=np.array([CL.index(Q1[k]) for k in sorted(Q1)]+[CL.index(Q1B[k]) for k in sorted(Q1B)])
def renfort(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    keep=[i for i in range(len(X)) if (j,i) not in L and M[i,3]>=14]
    return X[keep],np.array([CL.index(str(int(M[i,4]))) for i in keep])
XR3,yR3=renfort(12); X2,y2,_=q2()
def rot(im,a): S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,1); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
use1=int(sys.argv[1])
g4=np.array_split(np.unique((f4//6000).astype(int)),4); rng=np.random.default_rng(0); tot=np.zeros(6); t=time.time(); oof=np.zeros((len(y4),15))
for k in range(4):
    te=np.isin((f4//6000).astype(int),g4[k])
    Xs=[X3,X4[~te],XR3]+([X1] if use1 else []); ys=[y3,y4[~te],yR3]+([y1] if use1 else [])
    RX,Ry=build(Xs,ys,rng,kn=12); QX,Qy=build([X2],[y2],rng,kn=8,kx=1)
    net=train(init(),np.concatenate([RX,QX]),np.concatenate([Ry,Qy]),ep=6,rng=rng)
    P=np.mean([net.proba(prepx([rot(im,a) for im in X4[te]])) for a in (0,-12,12)],0); oof[te]=P; tot+=score(P,y4[te])
    print('pli',k,round(time.time()-t),flush=True)
print(f"P4 v12{'+P1' if use1 else ''} 3a: justes {100*tot[0]/tot[1]:.1f}% préc {100*tot[2]/max(tot[3],1):.1f}% ({int(tot[3])}) illis {100*tot[4]/tot[5]:.1f}%")
np.save(f'/home/claude/nuit21/oof_v12b_{use1}.npy',oof)
