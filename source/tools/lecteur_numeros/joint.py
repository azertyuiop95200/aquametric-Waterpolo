import sys, time, numpy as np
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
from q2set import q2
def renfort(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    keep=[i for i in range(len(X)) if (j,i) not in L and M[i,3]>=14]
    return X[keep],np.array([CL.index(str(int(M[i,4]))) for i in keep])
def rot(im,a,s=1.0):
    S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,s); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
XR3,yR3=renfort(12); X2,y2,f2=q2()
kn=int(sys.argv[1]); ep=int(sys.argv[2]); k2=int(sys.argv[3])   # k2 : répétitions des vignettes P2 lisibles
g4=np.array_split(np.unique((f4//6000).astype(int)),4); g2=np.array_split(np.unique((f2//6000).astype(int)),4)
rng=np.random.default_rng(0); t=time.time()
R11=nc.Reader.load(V11); perm=[R11.classes.index(c) for c in CL]
tot={(q,m):np.zeros(6) for q in ('P2','P4') for m in ('v11','v12','v12+tta3')}
oof4=np.zeros((len(y4),15)); oof2=np.zeros((len(y2),15))
for k in range(4):
    te4=np.isin((f4//6000).astype(int),g4[k]); te2=np.isin((f2//6000).astype(int),g2[k])
    RX,Ry=build([X3,X4[~te4],XR3],[y3,y4[~te4],yR3],rng,kn=kn)
    QX,Qy=build([X2[~te2]],[y2[~te2]],rng,kn=k2,kx=1)
    net=train(init(),np.concatenate([RX,QX]),np.concatenate([Ry,Qy]),ep=ep,rng=rng)
    for q,X,y,te,oof in (('P2',X2,y2,te2,oof2),('P4',X4,y4,te4,oof4)):
        Xt=X[te]; P11=R11.proba(list(Xt))[:,perm]; P12=net.proba(prepx(Xt))
        P3=np.mean([net.proba(prepx([rot(im,a) for im in Xt])) for a in (0,-12,12)],0); oof[te]=P3
        for m,P in (('v11',P11),('v12',P12),('v12+tta3',P3)): tot[(q,m)]+=score(P,y[te])
    print('pli',k,round(time.time()-t),flush=True)
for (q,m),s in tot.items():
    print(f"{q} {m:9s}: lisibles lus justes {100*s[0]/s[1]:.1f}% | précision {100*s[2]/max(s[3],1):.1f}% ({int(s[3])}) | illisibles→numéro {100*s[4]/s[5]:.1f}%")
np.savez(f'/home/claude/nuit21/oof_{kn}_{ep}_{k2}.npz',oof4=oof4,oof2=oof2,y4=y4,y2=y2)
