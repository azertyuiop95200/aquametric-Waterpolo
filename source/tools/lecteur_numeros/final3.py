import sys, json, numpy as np, cv2
exec(open('/home/claude/nuit21/v12b.py').read().split("use1=int")[0])
rng=np.random.default_rng(0)
RX,Ry=build([X3,X4,XR3,X1],[y3,y4,yR3,y1],rng,kn=12); QX,Qy=build([X2],[y2],rng,kn=8,kx=1)
net=train(init(),np.concatenate([RX,QX]),np.concatenate([Ry,Qy]),ep=6,rng=rng)
oof=np.load('/home/claude/nuit21/oof_v12b_1.npy'); C=np.zeros((15,15))
a=np.where(oof.max(1)>=0.5,oof.argmax(1),xi)
for yy,aa in zip(y4,a): C[yy,aa]+=1
z=np.load(V11); C=C+5*z['C']; C=C/C.sum(1,keepdims=True)
meta=json.loads(str(z['meta'])); meta.update(tta=[0,-12,12], version='v12b-P4', note='v11 affiné avec P1, P2, P3 et P4 (vignettes relues à la main) ; lecture sur 3 angles ; pour le P4 seulement')
out='/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros_v12.npz'
np.savez(out,C=C,meta=json.dumps(meta,ensure_ascii=False),**{k:v.astype(np.float32) for k,v in net.p.items()})
sys.path.insert(0,'/home/claude/aquametric-waterpolo/source'); from tracking3d import num_cnn
print('ok', num_cnn.Reader.load(out).tta)
