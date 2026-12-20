import sys,numpy as np; sys.path.insert(0,'/home/claude/aquametric-waterpolo/source'); sys.path.insert(0,'/tmp/num')
exec(open('/tmp/lab/labels.py').read())
from tracking3d import num_cnn as nc
import cnn_exp_data as D
from cnn import CNN
CL=D.CL; xi=CL.index('x')
def load(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X=R['X']
    idx=[i for i in range(len(X)) if L.get((j,i),'?')!='?']
    return X[idx], np.array([CL.index(L[(j,i)]) for i in idx])
J=int(sys.argv[1]); X,y=load(J); leg=y!=xi
x=np.array([D.prep(im) for im in X])[:,None].astype(np.float32)
R1=nc.Reader.load('/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros.npz'); perm=[R1.classes.index(c) for c in CL]
P={'actuel':R1.proba(list(X))[:,perm]}
for v in sys.argv[2].split(',') if len(sys.argv)>2 else []:
    n=CNN(len(CL)); z=np.load(f'/tmp/num/{v}_net.npz')
    for k in n.p: n.p[k]=z[k]
    P[v]=n.proba(x)
ens=[v for v in P if v!='actuel']
if len(ens)>1: P['ENS']=np.mean([P[v] for v in ens],0)
print(f'Q{J-9} propre : {leg.sum()} lisibles, {(~leg).sum()} illisibles')
for name,Pn in P.items():
    for th in (0.7,0.9):
        p,c=Pn.argmax(1),Pn.max(1); g=(p!=xi)&(c>=th)
        print(f"{name:7s} {th} lus justes {100*np.mean(((p==y)&g)[leg]):5.1f} % | précision {100*np.mean((p==y)[g]) if g.sum() else 0:5.1f} % ({g.sum()}) | illisibles→numéro {100*np.mean(g[~leg]):4.1f} %")
