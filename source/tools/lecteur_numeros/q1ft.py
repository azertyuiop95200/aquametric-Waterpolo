import sys, time, numpy as np, cv2
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
from q2set import q2
exec(open('/home/claude/nuit21/q1_labels.py').read())
z=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job10.npz'); pick=np.load('/home/claude/nuit21/q1_pick.npy')
ks=sorted(Q1); X1=z['X'][pick[ks]]; y1=np.array([CL.index(Q1[k]) for k in ks]); f1=z['meta'][pick[ks],0]
X2,y2,_=q2()
def rot(im,a): S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,1); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
k1=int(sys.argv[1]) if len(sys.argv)>1 else 12; others=int(sys.argv[2]) if len(sys.argv)>2 else 1
gq=np.array_split(np.unique((f1//6000).astype(int)),4); rng=np.random.default_rng(0)
R11=nc.Reader.load(V11); perm=[R11.classes.index(c) for c in CL]
tot={m:np.zeros(6) for m in ('v11','q1','q1+tta3')}; oof=np.zeros((len(y1),15)); t=time.time()
for k in range(4):
    te=np.isin((f1//6000).astype(int),gq[k])
    Xs=[X1[~te]]; ys=[y1[~te]]
    if others: Xs+= [X3,X4]; ys+=[y3,y4]
    RX,Ry=build(Xs,ys,rng,kn=k1)
    QX,Qy=build([X2],[y2],rng,kn=8,kx=1)
    net=train(init(),np.concatenate([RX,QX]),np.concatenate([Ry,Qy]),ep=6,rng=rng)
    Xt=X1[te]; P11=R11.proba(list(Xt))[:,perm]; P=net.proba(prepx(Xt)); P3=np.mean([net.proba(prepx([rot(im,a) for im in Xt])) for a in (0,-12,12)],0); oof[te]=P3
    for m,PP in (('v11',P11),('q1',P),('q1+tta3',P3)): tot[m]+=score(PP,y1[te])
    print('pli',k,te.sum(),round(time.time()-t),flush=True)
for m,s in tot.items(): print(f"P1 {m:8s}: lisibles lus justes {100*s[0]/s[1]:.1f}% | précision {100*s[2]/max(s[3],1):.1f}% ({int(s[3])}) | illisibles→numéro {100*s[4]/s[5]:.1f}%")
np.savez('/home/claude/nuit21/oof_q1.npz',oof=oof,y=y1)
