"""CPU elbow binding experiment. Units are millimetres; rotation is about +Z."""
from pathlib import Path
import numpy as np
import json, time, argparse
ROOT=Path(__file__).resolve().parent
S=json.loads((ROOT/'spec.json').read_text(encoding='utf8'))
L,R=S['length_mm']
X0,Y0=S['pivot_target_mm']
def profile(x):
    # Constant values at the ends, smooth bulges over the upper arm and forearm.
    return 29.0+13*np.exp(-((x+163)/99)**2)+10*np.exp(-((x-80)/65)**2)-9/(1+np.exp(-(x-178)/23))
def cloud(x,phi):
    x=x[:,None]
    r=profile(x)
    return np.stack([np.broadcast_to(x,(len(x),len(phi))),r*np.cos(phi),.89*r*np.sin(phi)],-1)
# Sparse graph. Last point on each ring is the axial centre.
GX=np.r_[-L,-225.,-175.,-145.,np.arange(-128.,129.,8.),145.,175.,225.,R]
M=12
GP=np.arange(M)*2*np.pi/M
G=cloud(GX,GP)
G=np.concatenate((G,G.mean(1,keepdims=True)),axis=1)
# dx,dy,left_span,right_span,central_resistance,inside_bias,shift,helper_peak,helper_power
KEYS=['dx','dy','left','right','concentration','inside','shift','peak','power']
BASE=np.array([0.,0.,64.,64.,0.,0.,0.,0.,1.])
LOW=np.array([-8.,-8.,32.,32.,-2.5,-.85,-24.,0.,.45])
HIGH=np.array([8.,8.,120.,120.,4.,.85,24.,1.,3.2])
def diffuse(params,steps=96):
    """Weighted Laplace relaxation on a ring-and-spoke graph; shared clocks for each batch."""
    p=params[:,:,None,None]
    x=GX[None,:,None]
    side=np.r_[np.cos(GP),0][None,None,:]
    neg,pos=p[:,2],p[:,3]
    left,right=x<=-neg,x>=pos
    u=np.broadcast_to(np.clip((x+neg)/(neg+pos),0,1),(len(p),len(GX),M+1)).copy()
    # series resistance around the hinge, asymmetric between inner and outer side
    mid=(x[:,:-1]+x[:,1:])*.5
    edge=np.exp(-(p[:,4]+2*p[:,5]*side)*np.exp(-((mid-p[:,6]*side)/38.)**2))
    edge*=8/np.diff(x,axis=1)
    ca=np.zeros_like(u); cb=ca.copy()
    ca[:,1:]=edge; cb[:,:-1]=edge
    circum=.10
    spoke=.012
    den=ca+cb
    den[:,:,:M]+=2*circum+spoke
    den[:,:,M]+=M*spoke
    inv=1/den
    inv[left.repeat(M+1,axis=2)|right.repeat(M+1,axis=2)]=0
    # Jacobi starting from the linear solution, Dirichlet conditions on both ends.
    a=np.empty_like(u)
    for step in range(steps):
        a[:,0]=0
        a[:,1:]=ca[:,1:]*u[:,:-1]
        a[:,:-1]+=cb[:,:-1]*u[:,1:]
        a[:,:,1:M]+=circum*u[:,:,:M-1]
        a[:,:,:M-1]+=circum*u[:,:,1:M]
        a[:,:,0]+=circum*u[:,:,M-1]
        a[:,:,M-1]+=circum*u[:,:,0]
        a[:,:,:M]+=spoke*u[:,:,M:]
        a[:,:,M]=a[:,:,M]+spoke*u[:,:,:M].sum(2)
        u=a*inv+right
    # Build a half-angle elbow influence from the harmonic coordinate.
    h=p[:,7]*np.maximum(0.,4*u*(1-u))**p[:,8]
    return np.stack(((1-u)*(1-h),u*(1-h),h),axis=-1)
def sample(W,x,phi):
    """Interpolate surface weights periodically on the sparse proxy."""
    ix=np.clip(np.searchsorted(GX,x,side='right')-1,0,len(GX)-2)
    f=((x-GX[ix])/(GX[ix+1]-GX[ix]))[None,:,None,None]
    ip=phi*M/(2*np.pi)
    q=(ip%1)[None,None,:,None]
    j=(np.floor(ip).astype(int))%M
    t=W[:,ix,:M]*(1-f)+W[:,ix+1,:M]*f
    return t[:,:,j]*(1-q)+t[:,:,(j+1)%M]*q
def sample_axis(W,x):
    ix=np.clip(np.searchsorted(GX,x,side='right')-1,0,len(GX)-2)
    f=((x-GX[ix])/(GX[ix+1]-GX[ix]))[None,:,None,None]
    return W[:,ix,M:]*(1-f)+W[:,ix+1,M:]*f
def grid(mode):
    # Search, development and locked-test grids never share interior rings.
    configs={'train':(31,12,.25,123),'dev':(43,17,.37,354),
             'test':(87,31,.63,789),'stress':(87,31,.63,789),
             'mesh':(141,40,0.,0)}
    n,m,phase,seed=configs[mode]
    if mode=='mesh': x=np.linspace(-L,R,n)
    else:
        rng=np.random.default_rng(seed)
        x=np.linspace(-132.,132.,n)
        x[1:-1]+=rng.uniform(-.27,.27,n-2)*np.diff(x)[0]
        x=np.r_[-L,-230,-160,x,160,230,R]
    return x,(np.arange(m)+phase)*2*np.pi/m
def transform(P,W,params,deg):
    """Row-major arrays [batch, axial, circumferential, xyz]. Linear blend skinning."""
    a=np.deg2rad(deg)
    pivot=params[:,None,None,0]+1j*params[:,None,None,1]
    v=P[...,0]+1j*P[...,1]
    factor=W[...,1]*(np.exp(1j*a)-1)+W[...,2]*(np.exp(.5j*a)-1)
    out=v+factor*(v-pivot)
    return np.stack((out.real,out.imag,np.broadcast_to(P[...,2],out.shape)),axis=-1)
def det(a,b,c):
    return np.sum(np.cross(a,b)*c,axis=-1)
def cells(p,c):
    """Three oriented tetrahedra per triangular prism between adjacent rings."""
    aa=c[:,:-1]; dd=c[:,1:]
    bb=p[:,:-1]; ee=p[:,1:]
    cc=np.roll(bb,-1,axis=2); ff=np.roll(ee,-1,axis=2)
    return np.stack((det(bb-aa,cc-aa,ff-aa),det(bb-aa,ff-aa,ee-aa),det(dd-aa,ee-aa,ff-aa)),axis=-1)
def norm(v):
    return np.sqrt(np.sum(v*v,axis=-1))
def field(p,kind):
    W=diffuse(p)
    if kind=='rigid': W[:]=[1.,0.,0.]
    if kind=='hard':
        W[:]=[1.,0.,0.]
        W[:,GX>0]=[0.,1.,0.]
    return W
def metrics(params,W,x,phi,deg):
    P=cloud(x,phi)
    C=np.zeros((len(x),1,3));C[:,0,0]=x
    T=transform(P,sample(W,x,phi),params,deg)
    U=transform(C,sample_axis(W,x),params,deg)
    # Targets are computed from rest geometry and fixed task data only.
    a=np.deg2rad(deg)
    z0=X0+1j*Y0
    target=z0+(R-z0)*np.exp(1j*a)
    wrist=np.abs(U[:,-1,0,0]+1j*U[:,-1,0,1]-target)
    selected=np.abs(x)>=125.
    z=P[selected,:,0]+1j*P[selected,:,1]
    goal=z0+(z-z0)*np.exp(1j*a*(x[selected,None]>0.))
    anchors=np.abs(T[...,0][:,selected]+1j*T[...,1][:,selected]-goal).max(axis=(1,2))
    # Check a separate centre ring so migrating the crease cannot improve the score.
    x_mid=np.zeros(1)
    central=transform(cloud(x_mid,phi),sample(W,x_mid,phi),params,deg)[:,0]
    cc=central-central.mean(axis=1,keepdims=True)
    normal=np.cross(cc,np.roll(cc,-1,axis=1)).sum(axis=1)
    target_n=np.array([np.cos(a/2),np.sin(a/2),0.])
    tilt=np.rad2deg(np.arccos(np.clip((normal@target_n)/np.maximum(norm(normal),1.e-12),-1.,1.)))
    local=np.abs(x)<=S['region_mm']
    p,c=P[None,local],C[None,local]
    t,u=T[:,local],U[:,local]
    ref=cells(p,c)
    vol=cells(t,u)/ref
    # Cross sections reconstructed from the surface, independent of axis translation.
    def area(v):
        v=v-v.mean(axis=2,keepdims=True)
        return .5*norm(np.cross(v,np.roll(v,-1,axis=2)).sum(axis=2))
    ratio=area(t)/area(p)
    area_err=np.abs(1-ratio).max(axis=1)
    axial=norm(np.diff(t,axis=1))/norm(np.diff(p,axis=1))-1
    ring=norm(t-np.roll(t,1,axis=2))/norm(p-np.roll(p,1,axis=2))-1
    stretch=np.sqrt((np.mean(axial**2,axis=(1,2))+np.mean(ring**2,axis=(1,2)))*.5)
    # Fraction of locally inverted cells and volume-weighted absolute distortion.
    flip=(vol<=0).mean(axis=(1,2,3))
    vol_mae=(np.abs(vol-1)*np.abs(ref)).sum(axis=(1,2,3))/np.abs(ref).sum()
    worst=np.maximum(0.,-vol.min(axis=(1,2,3)))
    loss=1.2*stretch+1.7*area_err+vol_mae+12.*flip+.8*worst
    return dict(wrist=wrist,tilt=tilt,anchor=anchors,area=area_err,stretch=stretch,volume=vol_mae,
                flip=flip,inversion=worst,geom=loss)
def evaluate(params,kind,mode,angles=None):
    x,phi=grid(mode)
    if angles is None: angles=S[mode+'_deg']
    W=field(params,kind)
    vals=[metrics(params,W,x,phi,deg) for deg in angles]
    data={k:np.array([v[k] for v in vals]).T for k in vals[0]}
    # A hard feasibility gate precedes geometry. A tiny motion term breaks near-ties.
    excess=np.maximum(0,data['wrist'].max(1)-S['wrist_limit_mm'])+np.maximum(0,data['anchor'].max(1)-S['anchor_limit_mm'])
    excess+=np.maximum(0,data['tilt'].max(1)-S['section_limit_deg'])
    score=data['geom'].mean(1)+.25*data['geom'].max(1)+.03*data['anchor'].max(1)+.005*data['tilt'].max(1)+100*(excess>0)+excess
    data.update(score=score)
    return data
def summary(data):
    return {k:round(float(v[0].max()),6) for k,v in data.items()}
def search(seed,helper,count=48,rounds=7):
    rng=np.random.default_rng(seed)
    pool=LOW+(HIGH-LOW)*rng.random((count,len(LOW)))
    pool[:count//3,:2]=0.
    pool[:count//4,3]=pool[:count//4,2]
    pool[0]=BASE
    if helper:
        pool[0,7]=1.
        pool[1:count//3,7]=rng.uniform(.65,1.,count//3-1)
    history=[]
    for i in range(rounds):
        if not helper: pool[:,7:]=[0.,1.]
        vals=evaluate(pool,'solve','train')
        rank=np.argsort(vals['score'])
        elite=pool[rank[:max(count//6,3)]]
        best=elite[0].copy()
        history.append(dict(round=i+1,score=float(vals['score'][rank[0]]),
                            feasible=int((vals['score']<100).sum()),best=best.tolist()))
        if i==rounds-1: break
        pool=elite[rng.integers(0,len(elite),count)]
        pool+=rng.normal(size=pool.shape)*(HIGH-LOW)*(.165*.68**i)
        pool=np.clip(pool,LOW,HIGH)
        pool[::3,:2]=0.
        pool[1::5,7]=1.
        pool[::6,3]=pool[::6,2]
        pool[0]=best
    return dict(seed=seed,params=best.tolist(),history=history)
def trial():
    results={}
    for name,params in [('rigid',BASE),('hard',BASE),('base',BASE),('helper',np.r_[BASE[:7],1.,1.])]:
        results[name]=summary(evaluate(params[None],name,'train'))
    for k,v in results.items():print(k,v)
    for h in [False,True]:
        start=time.perf_counter()
        ss=search(S['seeds'][0],h)
        pp=np.array(ss['params'])[None]
        print('helper',h,'sec',round(time.perf_counter()-start,2),'params',pp.round(2))
        print(summary(evaluate(pp,'solve','dev')))
if __name__=='__main__':trial()

