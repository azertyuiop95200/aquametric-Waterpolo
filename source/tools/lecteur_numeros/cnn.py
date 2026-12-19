"""Petit CNN en numpy (aucune bibliothèque d'apprentissage profond disponible) : conv3x3(16)-relu-pool-conv3x3(32)-relu-pool-fc128-relu-fc(K)"""
import numpy as np
def im2col(x,k=3):
    N,C,H,W=x.shape; p=k//2
    xp=np.pad(x,((0,0),(0,0),(p,p),(p,p)))
    cols=np.empty((N,C,k,k,H,W),x.dtype)
    for i in range(k):
        for j in range(k): cols[:,:,i,j]=xp[:,:,i:i+H,j:j+W]
    return cols.transpose(0,4,5,1,2,3).reshape(N*H*W,C*k*k)
def col2im(cols,shape,k=3):
    N,C,H,W=shape; p=k//2
    cols=cols.reshape(N,H,W,C,k,k).transpose(0,3,4,5,1,2)
    xp=np.zeros((N,C,H+2*p,W+2*p),cols.dtype)
    for i in range(k):
        for j in range(k): xp[:,:,i:i+H,j:j+W]+=cols[:,:,i,j]
    return xp[:,:,p:p+H,p:p+W]
class CNN:
    def __init__(s,K,c1=16,c2=32,h=128,size=32,seed=0):
        r=np.random.default_rng(seed); s.size=size
        s.p={'W1':r.normal(0,np.sqrt(2/9),(9,c1)).astype(np.float32),'b1':np.zeros(c1,np.float32),
             'W2':r.normal(0,np.sqrt(2/(9*c1)),(9*c1,c2)).astype(np.float32),'b2':np.zeros(c2,np.float32),
             'W3':r.normal(0,np.sqrt(2/(c2*(size//4)**2)),(c2*(size//4)**2,h)).astype(np.float32),'b3':np.zeros(h,np.float32),
             'W4':r.normal(0,np.sqrt(1/h),(h,K)).astype(np.float32),'b4':np.zeros(K,np.float32)}
        s.m={k:np.zeros_like(v) for k,v in s.p.items()}; s.v={k:np.zeros_like(v) for k,v in s.p.items()}; s.t=0
    def forward(s,x,train=False):
        p=s.p; N=x.shape[0]; S=s.size
        c1=im2col(x)                                   # N*S*S, 9
        a1=np.maximum(c1@p['W1']+p['b1'],0).reshape(N,S,S,-1).transpose(0,3,1,2)
        C1=a1.shape[1]
        a1r=a1.reshape(N,C1,S//2,2,S//2,2); m1=a1r.max((3,5))
        c2=im2col(m1)
        a2=np.maximum(c2@p['W2']+p['b2'],0).reshape(N,S//2,S//2,-1).transpose(0,3,1,2)
        C2=a2.shape[1]
        a2r=a2.reshape(N,C2,S//4,2,S//4,2); m2=a2r.max((3,5))
        f=m2.reshape(N,-1)
        h=np.maximum(f@p['W3']+p['b3'],0)
        if train:
            s.mask=((np.random.random(h.shape)>0.3)/0.7) if getattr(s,'drop',True) else np.ones_like(h); h=h*s.mask
        o=h@p['W4']+p['b4']
        if train: s.cache=(x,c1,a1,a1r,m1,c2,a2,a2r,m2,f,h)
        return o
    def proba(s,x):
        out=[]
        for i in range(0,len(x),256):
            o=s.forward(x[i:i+256]); o=o-o.max(1,keepdims=True); e=np.exp(o); out.append(e/e.sum(1,keepdims=True))
        return np.vstack(out)
    def step(s,x,y,lr=1e-3,wd=1e-4):
        p=s.p; N=x.shape[0]; S=s.size
        o=s.forward(x,True); o=o-o.max(1,keepdims=True); e=np.exp(o); P=e/e.sum(1,keepdims=True)
        loss=-np.log(P[np.arange(N),y]+1e-9).mean()
        d=P; d[np.arange(N),y]-=1; d/=N
        x,c1,a1,a1r,m1,c2,a2,a2r,m2,f,h=s.cache
        g={}
        g['W4']=h.T@d; g['b4']=d.sum(0); dh=d@p['W4'].T*s.mask; dh*= (h>0)
        g['W3']=f.T@dh; g['b3']=dh.sum(0); df=(dh@p['W3'].T).reshape(m2.shape)
        # unpool 2
        mk=(a2r==m2[:,:,:,None,:,None]); da2=(mk*df[:,:,:,None,:,None]).reshape(a2.shape)*(a2>0)
        da2c=da2.transpose(0,2,3,1).reshape(-1,da2.shape[1])
        g['W2']=c2.T@da2c; g['b2']=da2c.sum(0); dm1=col2im(da2c@p['W2'].T,m1.shape)
        mk=(a1r==m1[:,:,:,None,:,None]); da1=(mk*dm1[:,:,:,None,:,None]).reshape(a1.shape)*(a1>0)
        da1c=da1.transpose(0,2,3,1).reshape(-1,da1.shape[1])
        g['W1']=c1.T@da1c; g['b1']=da1c.sum(0)
        if lr==0: return g
        s.t+=1; b1,b2=0.9,0.999
        for k in p:
            gk=g[k]+(wd*p[k] if k[0]=='W' else 0)
            s.m[k]=b1*s.m[k]+(1-b1)*gk; s.v[k]=b2*s.v[k]+(1-b2)*gk*gk
            mh=s.m[k]/(1-b1**s.t); vh=s.v[k]/(1-b2**s.t)
            p[k]-=lr*mh/(np.sqrt(vh)+1e-8)
        return loss
