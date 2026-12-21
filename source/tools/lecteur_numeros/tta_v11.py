import sys, numpy as np, cv2
sys.path.insert(0,'/home/claude/aquametric-waterpolo/source')
from tracking3d import num_cnn as nc
exec(open('/home/claude/nuit21/q1_labels.py').read())
CL=[str(i) for i in range(1,15)]+['x']; xi=14
z=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job10.npz'); pick=np.load('q1_pick.npy')
ks=sorted(Q1); X1=z['X'][pick[ks]]; y1=np.array([CL.index(Q1[k]) for k in ks])
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/etiquettes_q3_q4_claude.py').read())
R=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job13.npz'); idx=[i for i in range(len(R['X'])) if L.get((13,i),'?')!='?']
X4=R['X'][idx]; y4=np.array([CL.index(L[(13,i)]) for i in idx])
R11=nc.Reader.load(); perm=[R11.classes.index(c) for c in CL]
def rot(im,a): S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,1); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
for nm,X,y in (('P1',X1,y1),('P4',X4,y4)):
    for tn,angs in (('sans',[0]),('3 angles',[0,-12,12])):
        P=np.mean([R11.proba([rot(im,a) for im in X])[:,perm] for a in angs],0); leg=y!=xi
        for th in (0.5,0.7):
            p,c=P.argmax(1),P.max(1); g=(p!=xi)&(c>=th)
            print(f"{nm} v11 {tn:8s} th{th}: justes {100*np.mean(((p==y)&g)[leg]):.1f}% préc {100*np.mean((p==y)[g]):.1f}% ({g.sum()}) illis {100*np.mean(g[~leg]):.1f}%")
