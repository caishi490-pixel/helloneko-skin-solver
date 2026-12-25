"""TinySkin. Local-coordinate input in mm, angles in degrees. NumPy only at inference."""
from pathlib import Path
import numpy as np,json
BASE=Path(__file__).resolve().parent
prior=json.loads((BASE/'prior.json').read_text(encoding='utf8'))
GX=np.r_[-300.,-225.,-175.,-145.,np.arange(-128.,129.,8.),145.,175.,225.,260.]
qgrid=np.arange(40.,129.,8.)
sg=np.array(prior['smooth'])
old=np.array(prior['contact'])
j=np.searchsorted(GX,qgrid)
f=sg[j,0,1];u=sg[j,0,0];h=sg[j,0,2]
qold=(old[j,0,2]-h)/(1-h)
sizes=np.array([0.,40.,64.,80.,96.,112.,128.,144.])
def radii(g,x):
    x=np.asarray(x)[None,:]
    s,b,t,a,c,p,r=g[:,3:,None].transpose(1,0,2)
    return s*(29.+(13+b)*np.exp(-((x+163+p)/99)**2)+(10+t)*np.exp(-((x-80+r)/65)**2)-9/(1+np.exp(-(x-178)/23))+a*np.exp(-(x/46)**2)+c*np.tanh(x/78))
def cases(n,seed):
    rng=np.random.default_rng(seed)
    return rng.uniform([.91,.91,133.,.85,-3,-3,-4,-2,-22,-14],[1.09,1.09,149.,1.15,3,3,4,2,22,14],size=(n,10))
def features(g):
    return np.column_stack((g[:,:3],radii(g,-sizes),radii(g,sizes[1:])))
def diagram(g):
    """Signed bisector separation at matched stations; this is a proxy, not a 3-D collision detector."""
    a=np.deg2rad(g[:,2:3]/2)
    c,s=np.cos(a),np.sin(a)
    l=g[:,0:1]*qgrid;r=g[:,1:2]*qgrid
    ri=radii(g,-qgrid);ro=radii(g,qgrid)
    gap=(l+r)*(c+h*(1-c))-(ri+ro)*s*(f-u)
    gain=l+r-gap
    lever=2*np.sin(a/2)*np.sqrt(np.maximum(l*l+ri*ri,r*r+ro*ro))
    return gap,gain,lever
def limit(q,lever):
    q=np.clip(q,0,.18).copy()
    q[:,-1]=np.minimum(q[:,-1],3.85/lever[:,-1])
    q[:,-2]=np.minimum(q[:,-2],np.maximum(0,(3.85/lever[:,-1]-.625*q[:,-1])/.375))
    return q
def teacher(g):
    gap,gain,lever=diagram(g)
    q=np.maximum(0,(1.8-gap)/np.maximum(1,gain))
    # Spread the correction to neighbours without erasing the clearance constraint.
    for _ in range(5):
        t=np.pad(q,((0,0),(1,1)))
        q=np.maximum(q,.35*t[:,:-2]+.25*t[:,1:-1]+.35*t[:,2:])
    return limit(q,lever)
def field(q):
    corr=np.zeros((len(GX),13))
    angular=np.maximum(0,np.cos(2*np.pi*np.arange(12)/12))**2.32
    corr[j,:12]=np.asarray(q)[:,None]*angular
    corr[len(GX)-1-j]=corr[j]
    corr[:,12]=corr[:,:12].mean(axis=1)
    w=sg*(1-corr[...,None]);w[...,2]+=corr
    return w
def predict(g,checkpoint=None,repair=False):
    g=np.asarray(g,dtype=float).reshape((-1,10))
    with np.load(checkpoint or BASE/'tiny_mlp.npz') as net:
        x=(features(g)-net['mean'])/net['std']
        for i in range(3):
            x=x@net['w'+str(i)].T+net['b'+str(i)]
            if i<2:x=x/(1+np.exp(-x))
        q=np.maximum(0,x*.05)
    gap,gain,lever=diagram(g)
    if repair:q=np.maximum(q,(1.5-gap)/np.maximum(gain,1.))
    return limit(q,lever)
if __name__=='__main__':
    g=np.array([[1,1,149,1,0,0,0,0,0,0]],float)
    q=predict(g,repair=True)
    weights=field(q[0])
    print('shape',weights.shape,'max weight sum error',abs(1-weights.sum(-1)).max())
    np.save(BASE/'example_weights.npy',weights)
