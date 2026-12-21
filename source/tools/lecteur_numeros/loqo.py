"""v13 : lecteur général. Test « quart-temps jamais vu » : on apprend sur 3 quart-temps (+ P2 toujours, sauf quand on
teste P2) et on teste sur le 4e. Deux départs : depuis v11 (affinage) ou depuis zéro."""
import sys, time, numpy as np, cv2
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
from q2set import q2
exec(open('/home/claude/nuit21/q1_labels.py').read())
z=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job10.npz'); pick=np.load('/home/claude/nuit21/q1_pick.npy')
ks=sorted(Q1); X1=z['X'][pick[ks]]; y1=np.array([CL.index(Q1[k]) for k in ks])
X2,y2,_=q2()
def renfort(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    keep=[i for i in range(len(X)) if (j,i) not in L and M[i,3]>=14]
    return X[keep],np.array([CL.index(str(int(M[i,4]))) for i in keep])
XR3,yR3=renfort(12)
D={'P1':(X1,y1),'P2':(X2,y2),'P3':(np.concatenate([X3,XR3]),np.concatenate([y3,yR3])),'P4':(X4,y4)}
TEST={'P1':(X1,y1),'P2':(X2,y2),'P3':(X3,y3),'P4':(X4,y4)}
def rot(im,a): S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,1); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
mode=sys.argv[1]; ep=int(sys.argv[2]); kn=int(sys.argv[3])
rng=np.random.default_rng(0); R11=nc.Reader.load(V11); perm=[R11.classes.index(c) for c in CL]; t=time.time()
for q in ('P1','P4','P3','P2'):
    Xs=[D[k][0] for k in D if k!=q]; ys=[D[k][1] for k in D if k!=q]
    Xtr,ytr=build(Xs,ys,rng,kn=kn)
    net=init() if mode=='ft' else CNN(15,seed=1)
    lr=3e-4 if mode=='ft' else 1e-3
    for e in range(ep):
        p=rng.permutation(len(Xtr))
        for b in range(0,len(p),64): idx=p[b:b+64]; net.step(Xtr[idx],ytr[idx],lr=lr if e<ep-2 else lr/3)
    Xt,yt=TEST[q]
    P11=np.mean([R11.proba([rot(im,a) for im in Xt])[:,perm] for a in (0,-12,12)],0)
    P=np.mean([net.proba(prepx([rot(im,a) for im in Xt])) for a in (0,-12,12)],0)
    for nm,PP in (('v11 3a',P11),(f'v13{mode} 3a',P)):
        for th in (0.5,0.7):
            s=score(PP,yt,th); print(f"{q} {nm:9s} th{th}: justes {100*s[0]/s[1]:.1f}% préc {100*s[2]/max(s[3],1):.1f}% ({int(s[3])}) illis {100*s[4]/s[5]:.1f}%",flush=True)
    print(q,round(time.time()-t),'s',flush=True)
