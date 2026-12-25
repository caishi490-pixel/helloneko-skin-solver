"""Second experiment. Fix the joint, diffuse three source bands, penalize inner folds."""
from evaluate import *
# Distribution in each direction. Negative y is the outside, positive y the inside.
# Four parameters each: helper source half-length, axial diffusion distance,
# fraction seeded for guide, diffusion distance for the direct 2-bone mixture.
LIM0=np.tile([10.,10.,.05,12.],3)
LIM1=np.tile([80.,64.,1.,68.],3)
K=np.arange(-200,201,4,dtype=float)
HALF=np.arange(7)
def new_field(params):
    # Smooth interpolation around the circumference, continuous at the axis.
    f=(np.cos(GP[HALF])+1)*.5
    coeff=np.stack([(1-f)**2,2*f*(1-f),f*f],axis=-1)
    p=(coeff@params.reshape((-1,3,4)))[:,:,None,None,:]
    span,sigma,peak,direct=[p[...,i] for i in range(4)]
    valid=(GX>=0)&(GX<128)
    x=GX[valid][None,None,:,None]
    y=K[None,None,None,:]
    hard=np.clip(.5+(y-span)/4,0,1)
    lower=np.clip(.5+(-y-span)/4,0,1)
    # 1D heat kernels along each meridian, with a smooth cutoff at the anchors.
    ker=np.exp(-.5*((x-y)/sigma)**2)
    ker/=ker.sum(-1,keepdims=True)
    u0=(ker*lower).sum(-1)
    u1=(ker*hard).sum(-1)
    aux=np.exp(-.5*((x-y)/direct)**2)
    val=(aux*np.clip(.5+y/4,0,1)).sum(-1)/aux.sum(-1)
    blend=np.clip((128-x[...,0])/40,0,1)
    blend=blend**2*(3-2*blend)
    ph=peak[...,0]
    u=(ph*u0+(1-ph)*(1-val))*blend
    h=ph*(1-u0-u1)*blend
    A=np.stack([u,1-h-u,h],axis=-1).transpose(0,2,1,3)
    A=np.concatenate([A,A[:,:,5:0:-1]],axis=2)
    A=np.concatenate([A,A.mean(axis=2,keepdims=True)],axis=2)
    W=np.empty((len(p),len(GX),M+1,3));W[:,GX>=128]=[0,1,0]
    W[:,valid]=A
    W[:,GX<0]=W[:,GX>0][:,::-1,:][:,:,:,[1,0,2]]
    return np.clip(W,0,1)
def bend(p):
    v=np.diff(p,axis=1)
    d=v/np.maximum(norm(v)[...,None],1e-12)
    return norm(np.diff(d,axis=1))
def roughness(W,deg,m=12):
    x=np.arange(-136.,137.,8.)
    q=2*np.pi*np.arange(m)/m
    T=transform(cloud(x,q),sample(W,x,q),np.zeros((len(W),2)),deg)
    change=bend(T)
    peak=change.max(axis=(1,2))
    rms=np.sqrt((change**2).mean(axis=(1,2)))
    return peak,rms
def assessment(params,angles=(60,105,120,130),mode='fast'):
    W=new_field(params)
    p=np.zeros((len(params),2))
    if mode=='fast':
        x=np.r_[-L,-160.,np.arange(-136.,137.,8.),160.,R]
        q=GP
    else:x,q=grid(mode)
    results=[metrics(p,W,x,q,a) for a in angles]
    d={k:np.stack([v[k] for v in results],axis=1) for k in results[0]}
    peak,rms=roughness(W,angles[-1])
    d['corner']=np.rad2deg(2*np.arcsin(np.clip(peak/2,0,1)))[:,None]
    d['rms']=rms[:,None]
    # Soft training penalties, hard pass criteria evaluated separately.
    d['score']=d['geom'].mean(1)+.25*d['geom'].max(1)+.37*peak+.65*rms
    for k,limit,weight in [('area',.19,2.),('stretch',.275,3.),('volume',.22,1.),('anchor',3.,.3),('tilt',6.,.3),('inversion',0.,6.)]:
        d['score']+=weight*np.maximum(0,d[k].max(1)-limit)
    return d
def evolve(seed,rounds=25,count=64,angles=(60,105,120,130)):
    rng=np.random.default_rng(seed)
    pool=rng.uniform(LIM0,LIM1,size=(count,12))
    pool[:count//4,2::4]=1.
    pool[0]=np.tile([30.,22.,1.,34.],3)
    history=[]
    for i in range(rounds):
        d=assessment(pool,angles)
        idx=np.argsort(d['score'])
        elite=pool[idx[:max(4,count//8)]]
        best=elite[0].copy()
        history.append(dict(gen=i+1,score=float(d['score'][idx[0]]),p=best.tolist()))
        if i==rounds-1:break
        child=elite[rng.integers(0,len(elite),count)]
        mask=rng.random(size=child.shape)
        alt=elite[rng.integers(0,len(elite),count)]
        child=np.where(mask<.20,alt,child)
        child+=rng.normal(size=child.shape)*(LIM1-LIM0)*(.15*.89**i+.008)
        pool=np.clip(child,LIM0,LIM1)
        pool[0]=best
    return dict(seed=seed,params=best.tolist(),history=history)
def experiment():
    start=time.perf_counter()
    for end in [120,130,140]:
        test=evolve(897,rounds=14,angles=(60,105,115,end))
        p=np.array(test['params'])[None]
        print('end',end,p.round(2).tolist(),round(time.perf_counter()-start,2),flush=True)
        for a in [120,130,140]:
            d=assessment(p,[a],'mesh')
            print(a,{k:round(v,4) for k,v in summary(d).items() if k in ['anchor','area','stretch','volume','flip','inversion','corner','rms']})
if __name__=='__main__':experiment()
