import json, numpy as np
CL=[str(i) for i in range(1,15)]+['x']
def q2():
    d=json.load(open('/home/claude/aquametric-waterpolo/source/tracking3d/data/numeros_etiquettes_q2.json'))['vignettes']
    z=np.load('/mnt/user-data/uploads/app/_donnees/numeros_job11.npz'); X,M=z['X'],z['meta']
    key={(int(e['frame']),round(e['u'])):e['lu'] for e in d}
    xs,ys,fs=[],[],[]
    for i,m in enumerate(M):
        lu=key.get((int(m[0]),round(float(m[1]))),'?')
        if lu=='?': continue
        ys.append(CL.index('x') if lu is None else CL.index(str(int(''.join(c for c in lu if c.isdigit()))))); xs.append(X[i]); fs.append(m[0])
    return np.array(xs),np.array(ys),np.array(fs)
if __name__=='__main__':
    X,y,_=q2(); print(len(y),'vignettes Q2 étiquetées,',(y!=14).sum(),'lisibles')
