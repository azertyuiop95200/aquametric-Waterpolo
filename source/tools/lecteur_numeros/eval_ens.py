import sys,numpy as np,cv2; sys.path.insert(0,'/home/claude/aquametric-waterpolo/source'); sys.path.insert(0,'/tmp/num')
from tracking3d import num_cnn as nc
import cnn_exp_data as D
from cnn import CNN
CL=D.CL; xi=CL.index('x')
def net(v):
    n=CNN(len(CL)); z=np.load(f'/tmp/num/{v}_net.npz')
    for k in n.p: n.p[k]=z[k]
    return n
R=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job13.npz'); X=R['X']; X96=R['X96']; m=R['meta']; I=R['info']
hsv=np.array([cv2.cvtColor(x,cv2.COLOR_BGR2HSV) for x in X96[:,15:60,30:66]]); dark=(hsv[...,2]<70).mean((1,2))
ok=(m[:,3]>=16)&np.where(I[:,0]=='A',dark<0.1,dark>0.08)
y=np.array([CL.index(str(int(v))) for v in m[:,4]]); seen=np.isin(y,[CL.index(v) for v in ('2','3','5','7','8','10','11','12')])&ok
Y10=np.load('/tmp/num/Y10_sorted.npy'); z=np.load('/tmp/num/b10_sorted.npz'); X10=z['X'][:len(Y10)]; k=Y10!='?'; X10,Y10=X10[k],Y10[k]
y10=np.array([xi if v=='x' else CL.index(v[1:]) for v in Y10]); leg=y10!=xi
x4=np.array([D.prep(im) for im in X])[:,None].astype(np.float32); x1=np.array([D.prep(im) for im in X10])[:,None].astype(np.float32)
R1=nc.Reader.load('/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros.npz'); perm=[R1.classes.index(c) for c in CL]
P4={'actuel':R1.proba(list(X))[:,perm]}; P1={'actuel':R1.proba(list(X10))[:,perm]}
for v in sys.argv[1].split(','):
    n=net(v); P4[v]=n.proba(x4); P1[v]=n.proba(x1)
ens=sys.argv[1].split(','); P4['ENS']=np.mean([P4[v] for v in ens],0); P1['ENS']=np.mean([P1[v] for v in ens],0)
for name in ['actuel']+ens+['ENS']:
    for th in (0.7,0.9):
        p,c=P4[name].argmax(1),P4[name].max(1); g=(p!=xi)&(c>=th)&seen
        p1,c1=P1[name].argmax(1),P1[name].max(1); g1=(p1!=xi)&(c1>=th)
        print(f"{name:7s} {th} | Q4 préc {100*np.mean((p==y)[g]) if g.sum() else 0:5.1f} rappel {100*((p==y)&(c>=th))[seen].mean():5.1f} | Q1 lus {100*np.mean(((p1==y10)&g1)[leg]):5.1f} préc {100*np.mean((p1==y10)[g1]):5.1f} illis->num {100*np.mean(g1[~leg]):4.1f}")
