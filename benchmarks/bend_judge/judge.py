"""BendJudge: pairwise ranking of synthetic elbow skins. Larger score is better."""
from pathlib import Path
import json, math
import torch
from torch import nn
import torch.nn.functional as F
ROOT=Path(__file__).resolve().parent
STATIONS=[-300,-225,-175,-145]+list(range(-128,129,8))+[145,175,225,260]
class Block(nn.Module):
    def __init__(self,w):
        super().__init__()
        self.branch=nn.Sequential(nn.GroupNorm(16,w),nn.SiLU(),nn.Conv1d(w,w,3,padding=1,bias=False),
                                  nn.GroupNorm(16,w),nn.SiLU(),nn.Conv1d(w,w,3,padding=1,bias=False))
    def forward(self,x):return x+self.branch(x)*.45
class Judge(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=nn.Sequential(nn.Conv1d(146,320,3,padding=1),*[Block(320) for _ in range(8)],nn.GroupNorm(16,320),nn.SiLU())
        self.head=nn.Sequential(nn.Linear(640,512),nn.SiLU(),nn.Dropout(.07),nn.Linear(512,128),nn.SiLU(),nn.Linear(128,1,bias=False))
    def forward(self,x):
        y=self.net(x)
        return self.head(torch.cat([y.mean(-1),y.amax(-1)],1)).flatten().float()
def encode(rest,pose,angle):
    """Inputs are [N,41,12,3] XYZ in millimetres and [N] desired bend in radians."""
    n=rest.shape[0]
    delta=pose.diff(dim=1)
    tangent=delta/torch.linalg.vector_norm(rest.diff(dim=1),dim=-1,keepdim=True).clamp_min(1e-5)
    t=torch.cat([tangent,tangent[:,-1:]],dim=1)
    k=t-torch.cat([t[:,:1],t[:,:-1]],dim=1)
    samples=torch.cat([rest/160,pose/160,t,k],-1).reshape(n,41,144)
    target=torch.stack((angle.cos(),angle.sin()),1)[:,None,:].expand(-1,41,-1)
    return torch.cat([samples,target],-1).transpose(1,2).contiguous()
def unit(v):return F.normalize(v,dim=-1,eps=1.e-6)
def length(v):return torch.linalg.vector_norm(v,dim=-1)
def cost(rest,p,a):
    # Independent geometric surrogates. No scoring terms are provided to the learned model.
    center=p.mean(2);rcenter=rest.mean(2)
    xyz=rcenter[:,-1,0]
    target=torch.stack((xyz*a.cos(),xyz*a.sin(),0*xyz),1)
    wrist=length(center[:,-1]-target)/xyz
    region=slice(4,-4)
    def area(p):
        t=p-p.mean(2,keepdim=True)
        return torch.linalg.cross(t,t.roll(-1,2)).sum(2)*.5
    ar=area(p[:,region]);a0=area(rest[:,region])
    collapse=(length(ar)/length(a0).clamp_min(.001)-1).abs().amax(1)
    dp=p[:,region].diff(dim=1)
    stretch=(length(dp)/length(rest[:,region].diff(dim=1)).clamp_min(.01)-1).square().mean((1,2)).sqrt()
    turn=length(unit(dp).diff(dim=1)).amax((1,2))
    # Axis reversal w.r.t. oriented ring normals.
    alignment=(unit(dp)*unit(ar[:,1:]+ar[:,:-1])[:,:,None,:]).sum(-1)
    fold=F.relu(.10-alignment).amax((1,2))
    # Gap estimated from multiple facing meridians in a common bisector frame.
    c=(a*.5).cos()[:,None,None];s=(a*.5).sin()[:,None,None]
    inner=p[:,:,:2]
    x=inner[...,0]*c+inner[...,1]*s
    gap=(x[:,26:38]-x[:,3:15].flip(1)).amin((1,2))
    contact=F.relu(1.5-gap)/24.
    return 2.8*wrist+1.6*collapse+1.1*stretch+.38*turn+.72*fold+1.2*contact
class Sampler:
    def __init__(self,device,seed,ood=False):
        self.device=device;self.gen=torch.Generator(device=device).manual_seed(seed)
        self.ood=ood
        prior=json.loads((ROOT/'prior.json').read_text(encoding='utf8'))
        self.base=torch.tensor([prior['smooth'],prior['contact']],device=device,dtype=torch.float32)[:,:,:12]
        self.x=torch.tensor(STATIONS,device=device,dtype=torch.float32)[None,:,None]
        self.phi=torch.arange(12,device=device)[None,None,:]*(math.pi/6)
    def rand(self,n,dim):return torch.rand(n,dim,1,1,device=self.device,generator=self.gen).unbind(1)
    @torch.no_grad()
    def batch(self,n):
        # Both members of a pair share geometry, target motion and sampling topology.
        z=self.rand(n,12);x=self.x;phi=self.phi
        scale=.82+.36*z[0] if not self.ood else torch.where(z[0]<.5,.68+.24*z[0],1.09+.22*z[0])
        angle=(36.+113*z[1])*(math.pi/180)
        xx=x*torch.where(x<0,.89+.22*z[2],.89+.22*z[3])
        rad=scale*(29+(9+8*z[4])*torch.exp(-((x+145+36*z[5])/99)**2)+(6+8*z[6])*torch.exp(-((x-65-33*z[7])/65)**2)-9*torch.sigmoid((x-178)/23)+(z[8]-.5)*7*torch.exp(-(x/48)**2))
        rad=rad*(1+.035*torch.sin(3*phi+6.28*z[9]))
        yy=rad*phi.cos();zz=rad*(.77+.27*z[10])*phi.sin()
        rest=torch.stack((xx.expand_as(yy),yy,zz),-1).repeat(2,1,1,1)
        a=angle.repeat(2,1,1)
        z=self.rand(n*2,16)
        # Vary direct skinning, guide intensity, diffusion width, local faults and anchor leakage.
        t=(x+(z[0]-.5)*46+(z[1]-.5)*18*phi.cos())/(8+z[2]*44)
        lower=torch.sigmoid(t)
        local=torch.exp(-.5*((x-210*(z[3]-.5))/(8+40*z[4]))**2)*(.5+.5*torch.cos(phi+6.28*z[5]))
        prior=self.base[0][None]+(self.base[1]-self.base[0])[None]*z[6][...,None]*1.55
        b=(z[7]**2)*.99
        guide=((1-b)*prior[...,2]+b*4*lower*(1-lower)*z[8]+(z[9]-.5)*local*.65*z[10]).clamp(0,1)
        mix=(1-b)*prior[...,1]/(1-prior[...,2]).clamp_min(.00001)+b*lower
        mix=(mix+(z[11]-.5)*local*.6*z[12]).clamp(0,1)
        fore=(1-guide)*mix
        leak=(z[13]<.12).float()*z[14]
        fore*=1-leak;guide*=1-leak
        co=1+fore*(a.cos()-1)+guide*((a*.5).cos()-1)
        si=fore*a.sin()+guide*(a*.5).sin()
        rx,ry,rz=rest.unbind(-1)
        p=torch.stack([rx*co-ry*si,rx*si+ry*co,rz],-1)
        score=cost(rest,p,a.flatten())
        diff=score[n:]-score[:n]
        return encode(rest,p,a.flatten()),diff
def load_judge(path,device='cpu'):
    state=torch.load(path,map_location=device,weights_only=True)
    net=Judge().to(device);net.load_state_dict(state['weights'])
    return net.eval()
def choose(model,rest,pose1,pose2,degrees):
    """Returns one score difference per pair. Positive means the model prefers pose1."""
    with torch.inference_mode():
        a=torch.deg2rad(degrees)
        return model(encode(rest,pose1,a))-model(encode(rest,pose2,a))

