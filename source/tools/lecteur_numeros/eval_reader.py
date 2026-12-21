import sys, numpy as np, cv2
sys.path.insert(0,'/home/claude/aquametric-waterpolo/source')
from tracking3d import num_cnn as nc
exec(open('/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/etiquettes_q3_q4_claude.py').read())
CL=[str(i) for i in range(1,15)]+['x']; xi=14
def load(j):
    R=np.load(f'/mnt/user-data/uploads/app/_donnees/renfort_job{j}.npz'); X=R['X']; I=R['info']
    idx=[i for i in range(len(X)) if L.get((j,i),'?')!='?']
    return X[idx], np.array([CL.index(L[(j,i)]) for i in idx]), I[idx]
def rot(im,a,s=1.0):
    S=im.shape[0]; A=cv2.getRotationMatrix2D((S/2,S/2),a,s); return cv2.warpAffine(im,A,(S,S),borderMode=cv2.BORDER_REFLECT)
def proba(R,X,tta=None):
    perm=[R.classes.index(c) for c in CL]
    if not tta: return R.proba(list(X))[:,perm]
    return np.mean([R.proba([rot(im,a,s) for im in X])[:,perm] for a,s in tta],0)
def report(name,P,y,team=None,allowed=None):
    if allowed is not None and team is not None:
        P=P.copy()
        for i,t in enumerate(team):
            for k in range(14):
                if str(k+1) not in allowed.get(t,CL): P[i,k]=0
        P=P/P.sum(1,keepdims=True)
    leg=y!=xi; out=[]
    for th in (0.7,0.9):
        p,c=P.argmax(1),P.max(1); g=(p!=xi)&(c>=th)
        out.append(f"th{th}: justes {100*np.mean(((p==y)&g)[leg]):4.1f}% préc {100*np.mean((p==y)[g]) if g.sum() else 0:4.1f}% ({g.sum()}) illis→num {100*np.mean(g[~leg]):4.1f}%")
    print(f"{name:26s}", ' | '.join(out))
if __name__=='__main__':
    for j in (12,13):
        X,y,I=load(j); print(f'--- job {j}: {len(y)} vignettes, {(y!=xi).sum()} lisibles ; équipes {dict(zip(*np.unique(I[:,0],return_counts=True)))}')
        for nm,f in (('v11 (déployé)','/home/claude/aquametric-waterpolo/source/tracking3d/data/lecteur_numeros.npz'),('v2 ancien','/home/claude/aquametric-waterpolo/source/tools/lecteur_numeros/lecteur_numeros_v2_ancien.npz')):
            R=nc.Reader.load(f)
            report(nm,proba(R,X),y)
            report(nm+' +TTA rot',proba(R,X,[(0,1),(-12,1),(12,1),(0,0.9),(0,1.1)]),y)
