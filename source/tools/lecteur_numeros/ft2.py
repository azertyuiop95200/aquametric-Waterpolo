import sys, time, numpy as np
sys.argv=[sys.argv[0]]+sys.argv[1:]
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
def renfort(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    keep=[i for i in range(len(X)) if (j,i) not in L and M[i,3]>=14]
    return X[keep],np.array([CL.index(str(int(M[i,4]))) for i in keep]),M[keep,0]
XR3,yR3,_=renfort(12); XR4,yR4,fR4=renfort(13)
print('renfort hors étiquettes propres : Q3',len(yR3),'Q4',len(yR4),flush=True)
def rot(im,a,s=1.0):
    S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,s); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
TTA=[(0,1),(-12,1),(12,1),(0,0.9),(0,1.1)]
kn=int(sys.argv[1]) if len(sys.argv)>1 else 12; ep=int(sys.argv[2]) if len(sys.argv)>2 else 6; useR=int(sys.argv[3]) if len(sys.argv)>3 else 1
groups=(f4//6000).astype(int); ug=np.unique(groups); folds=np.array_split(ug,4)
gR=(fR4//6000).astype(int)
tot={k:np.zeros(6) for k in ('v11','v12','v12+tta','v12+tta3','v11+tta')}; rng=np.random.default_rng(0); t=time.time()
R11=nc.Reader.load(V11); perm=[R11.classes.index(c) for c in CL]
for k,fg in enumerate(folds):
    te=np.isin(groups,fg); tr=~te; trR=~np.isin(gR,fg)
    Xs=[X3,X4[tr]]+([XR3,XR4[trR]] if useR else []); ys=[y3,y4[tr]]+([yR3,yR4[trR]] if useR else [])
    Xtr,ytr=build(Xs,ys,rng,kn=kn)
    net=train(init(),Xtr,ytr,ep=ep,rng=rng)
    Xt=X4[te]
    P12=net.proba(prepx(Xt)); P11=R11.proba(list(Xt))[:,perm]
    P12t=np.mean([net.proba(prepx([rot(im,a,s) for im in Xt])) for a,s in TTA],0)
    P11t=np.mean([R11.proba([rot(im,a,s) for im in Xt])[:,perm] for a,s in TTA],0)
    P12t3=np.mean([net.proba(prepx([rot(im,a,1) for im in Xt])) for a in (0,-12,12)],0)
    for nm,P in (('v11',P11),('v12',P12),('v12+tta',P12t),('v12+tta3',P12t3),('v11+tta',P11t)): tot[nm]+=score(P,y4[te])
    print('pli',k,round(time.time()-t),'s',flush=True)
for nm,s in tot.items():
    print(f"{nm:8s}: lisibles lus justes {100*s[0]/s[1]:.1f}% | précision {100*s[2]/max(s[3],1):.1f}% ({int(s[3])}) | illisibles→numéro {100*s[4]/s[5]:.1f}%")
