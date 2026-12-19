import sys; sys.path.insert(0,'/tmp/num')
import numpy as np
from synth import cap_sample
from feat import feats
z=np.load('/mnt/user-data/uploads/app/_donnees/numeros_job11.npz'); X=z['X']; Y=np.load('/tmp/num/Y.npy',allow_pickle=True)
xi=np.where(Y=='x')[0]
rng=np.random.default_rng(int(sys.argv[2]))
n=int(sys.argv[1]); imgs=[]; lab=[]
for k in range(n):
    num=int(rng.integers(1,14)) if rng.random()<0.85 else None
    imgs.append(cap_sample(rng,num,real_bg=X[rng.choice(xi)] if rng.random()<0.5 else None)); lab.append('x' if num is None else str(num))
np.savez_compressed(f'/tmp/num/syn_{sys.argv[2]}.npz',F=feats(imgs),y=np.array(lab),X=np.array(imgs))
