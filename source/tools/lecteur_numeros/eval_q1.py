import sys, numpy as np, cv2
sys.path.insert(0,'/home/claude/aquametric-waterpolo/source')
from tracking3d import num_cnn as nc
exec(open('/home/claude/nuit21/q1_labels.py').read())
CL=[str(i) for i in range(1,15)]+['x']; xi=14
z=np.load('/mnt/user-data/uploads/app/_donnees/bonnets_proches_job10.npz'); X=z['X']; pick=np.load('/home/claude/nuit21/q1_pick.npy')
ks=sorted(Q1); Xq=X[pick[ks]]; y=np.array([CL.index(Q1[k]) for k in ks])
print(len(y),'bonnets P1 lus à la main,',(y!=xi).sum(),'lisibles')
for nm,f in (('v11','lecteur_numeros.npz'),('v12','lecteur_numeros_v12.npz')):
    R=nc.Reader.load('/home/claude/aquametric-waterpolo/source/tracking3d/data/'+f); perm=[R.classes.index(c) for c in CL]
    P=R.proba(list(Xq))[:,perm]; leg=y!=xi
    for th in (0.5,0.7):
        p,c=P.argmax(1),P.max(1); g=(p!=xi)&(c>=th)
        print(f"{nm} th{th}: lisibles lus justes {100*np.mean(((p==y)&g)[leg]):.1f}% | précision {100*np.mean((p==y)[g]):.1f}% ({g.sum()}) | illisibles→numéro {100*np.mean(g[~leg]):.1f}%")
