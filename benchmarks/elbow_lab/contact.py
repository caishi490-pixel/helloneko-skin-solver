"""Third experiment: feed an independent surface-contact diagnostic back to the weights."""
from report import *
LO=np.array([.025,78.,10.,.8,0.])
HI=np.array([.125,114.,36.,3.8,.022])
# amplitude, centre, sigma, angular-power, tail at x=128 mm
def adjust(W,params):
    x=np.abs(GX)[None,:,None]
    f=np.r_[np.cos(GP),0][None,None,:]
    a,x0,s,k,tail=(v[:,None,None] for v in params.T)
    t=a*np.exp(-.5*((x-x0)/s)**2)
    t=np.where(x==128,tail,t)
    t=np.where(x>128,0,t)
    # More guide on the bend-facing side. Preserve partition of unity across all joints.
    t=t*np.maximum(f,0)**k
    h=t[:,:,:M].mean(axis=2);t[:,:,M]=h
    out=W*(1.-t[...,None]);out[...,2]+=t
    return out
def clearance(W,deg):
    # Facing surfaces evaluated on the bend plane. Sample the right and left
    # x positions separately at identical heights in the angle-bisector frame.
    x=np.arange(40.,165.,2.)
    q=np.array([0.])
    pos=np.concatenate([-x,x])
    t=transform(cloud(pos,q),sample(W,pos,q),np.zeros((len(W),2)),deg)
    z=(t[:,:,0,0]+1j*t[:,:,0,1])*np.exp(-.5j*np.deg2rad(deg))
    y=np.arange(57.,150.,1.)
    left,right=np.split(z,2,axis=1)
    gap=np.array([np.interp(y,b.imag,b.real)-np.interp(y,a.imag,a.real) for a,b in zip(left,right)])
    # Reject non-monotone branches instead of trusting the interpolation in that case.
    bad=np.minimum(np.diff(left.imag,axis=1).min(1),np.diff(right.imag,axis=1).min(1))<=0
    gap[bad]=-100
    return gap.min(1)
def pressure(w,deg):
    # Include the exact 125 mm anchors even though the 4 mm display grid misses them.
    x=np.r_[np.arange(-145.,-124.,1.),np.arange(125.,146.,1.)]
    phi=GP
    pts=cloud(x,phi)
    actual=transform(pts,sample(w,x,phi),np.zeros((len(w),2)),deg)
    ideal=np.where((x>0)[:,None],np.exp(1j*np.deg2rad(deg)),1.)*(pts[...,0]+1j*pts[...,1])
    return np.abs(actual[...,0]+1j*actual[...,1]-ideal).max(axis=(1,2))
def optimize(W0,deg,seed=808,count=64,rounds=18):
    rng=np.random.default_rng(seed)
    pool=rng.uniform(LO,HI,size=(count,5))
    hist=[]
    for i in range(rounds):
        w=adjust(W0,pool)
        gap=clearance(w,deg)
        anch=pressure(w,deg)
        p=np.zeros((count,2))
        x=np.r_[-L,np.arange(-136.,137.,8.),R]
        d=metrics(p,w,x,GP,deg)
        corner,rms=roughness(w,deg)
        # Penalise violating the target gap rather than all compression.
        score=d['geom']+.25*corner+.4*rms+.003*anch+.25*pool[:,0]+2*np.maximum(0.,1.-gap)+20*np.maximum(0.,anch-3.95)
        score+=10*np.maximum(0.,d['area']-.216)+10*np.maximum(0.,d['volume']-.244)+10*d['inversion']
        rank=np.argsort(score);idx=rank[0]
        elite=pool[rank[:8]]
        hist.append(dict(round=i+1,score=float(score[idx]),p=pool[idx].tolist(),gap_mm=float(gap[idx]),anchor_mm=float(anch[idx])))
        pool=elite[rng.integers(0,8,count)]+rng.normal(size=pool.shape)*(HI-LO)*(.15*.8**i+.002)
        pool=np.clip(pool,LO,HI)
        pool[0]=elite[0]
    return hist
def run():
    a,b=locked()
    W0=new_field(np.array(b['best'])[None])
    sets=[]
    for deg in [150,149,148,147,145]:
        h=optimize(W0,deg)
        W=adjust(W0,np.array(h[-1]['p'])[None])
        v=values(np.zeros((1,2)),W,*grid('mesh'),[60,90,120,135,deg])
        good=bool(check(v,b['plan']).all() and h[-1]['gap_mm']>=.90 and h[-1]['anchor_mm']<=4)
        sets.append(dict(angle=deg,ok=good,history=h,probes=record(v)))
        print(deg,good,'gap',round(h[-1]['gap_mm'],3),'anchor',round(h[-1]['anchor_mm'],3),
            {k:round(v,4) for k,v in summary(v).items() if k in ['area','volume','corner','stretch','flip']},flush=True)
    selected=next(r for r in sets if r['ok'])
    save('contact_lock.json',dict(parent=digest(ROOT/'refined.json'),source=digest(ROOT/'contact.py'),runs=sets,selected=selected['angle'],params=selected['history'][-1]['p']))
if __name__=='__main__':run()

