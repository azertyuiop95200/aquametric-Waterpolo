import sys,numpy as np,cv2,collections; sys.path.insert(0,'/home/claude/aquametric-waterpolo/source'); sys.path.insert(0,'/tmp/num')
from tracking3d import num_cnn as nc
import cnn_exp_data as D
from cnn import CNN
CL=D.CL; xi=CL.index('x')
R=np.load('/mnt/user-data/uploads/app/_donnees/renfort_job13.npz'); X=R['X']; X96=R['X96']; m=R['meta']; I=R['info']
hsv=np.array([cv2.cvtColor(x,cv2.COLOR_BGR2HSV) for x in X96[:,15:60,30:66]]); dark=(hsv[...,2]<70).mean((1,2))
ok=(m[:,3]>=16)&np.where(I[:,0]=='A',dark<0.1,dark>0.08)
y=np.array([CL.index(str(int(v))) for v in m[:,4]])
seen=np.isin(y,[CL.index(v) for v in ('2','3','5','7','8','10','11','12')])&ok
print('Q4 propre (classes connues):',seen.sum())
def ev(name,P):
    p,c=P.argmax(1),P.max(1)
    for th in (0.7,0.9):
        g=(p!=xi)&(c>=th)&seen
        print(name,th,'donnés',g.sum(),'justes',int((p==y)[g].sum()),'préc',round(100*np.mean((p==y)[g]),1) if g.sum() else '-','rappel',round(100*((p==y)&(c>=th))[seen].mean(),1))
R1=nc.Reader.load('/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros.npz')
P=R1.proba(list(X)); P=P[:,[R1.classes.index(cl) for cl in CL]]; ev('actuel',P)
for v in sys.argv[1:]:
    net=CNN(len(CL)); z=np.load(f'/tmp/num/{v}_net.npz')
    for k in net.p: net.p[k]=z[k]
    net.drop=False
    ev(v,net.proba(np.array([D.prep(im) for im in X])[:,None].astype(np.float32)))
