import sys, json, time, numpy as np
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/v12_base.py').read().split("if __name__=='__main__':")[0])
from q2set import q2
def renfort(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X,M=R['X'],R['meta']
    keep=[i for i in range(len(X)) if (j,i) not in L and M[i,3]>=14]
    return X[keep],np.array([CL.index(str(int(M[i,4]))) for i in keep])
XR3,yR3=renfort(12); X2,y2,_=q2(); rng=np.random.default_rng(0)
RX,Ry=build([X3,X4,XR3],[y3,y4,yR3],rng,kn=12); QX,Qy=build([X2],[y2],rng,kn=8,kx=1)
net=train(init(),np.concatenate([RX,QX]),np.concatenate([Ry,Qy]),ep=6,rng=rng)
o=np.load('/home/claude/nuit21/oof_12_6_8.npz'); C=np.zeros((15,15))
for P,y in ((o['oof4'],o['y4']),(o['oof2'],o['y2'])):
    a=np.where(P.max(1)>=0.7,P.argmax(1),xi)
    for yy,aa in zip(y,a): C[yy,aa]+=1
z=np.load(V11); C=C+5*z['C']; C=C/C.sum(1,keepdims=True)
meta=json.loads(str(z['meta'])); meta.update(tta=[0,-12,12], version='v12-P4', note='v11 affiné avec P2, P3 et P4 (vignettes relues à la main) ; lecture sur 3 angles')
out='/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros_v12.npz'
np.savez(out,C=C,meta=json.dumps(meta,ensure_ascii=False),**{k:v.astype(np.float32) for k,v in net.p.items()})
sys.path.insert(0,'/home/claude/aquametric-waterpolo/source'); from tracking3d import num_cnn
R=num_cnn.Reader.load(out); print('chargé', R.tta, R.classes[:3], R.proba(list(X4[:3])).shape)
