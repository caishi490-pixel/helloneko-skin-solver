"""Audit the second lock on new angles, randomised rings, and changed thickness."""
from refine import *
import lab
import sys
def locked():
    a=audit_lock()
    b=json.loads((ROOT/'refined.json').read_text(encoding='utf8'))
    for key,file in [('source','refine.py'),('protocol','lock_refined.py'),('parent','lock.json')]:
        if b[key]!=digest(ROOT/file):raise ValueError('Recreate the lock first: '+file)
    return a,b
def independent():
    rng=np.random.default_rng(27731)
    x=np.linspace(-135.,135.,101)
    x[1:-1]+=rng.uniform(-1.,1.,len(x)-2)
    x=np.r_[-L,-230,-160,x,160,230,R]
    q=(np.arange(37)+.41)*2*np.pi/37
    return x,q
def values(p,W,x,q,angles):
    v=[metrics(p,W,x,q,a) for a in angles]
    d={k:np.stack([res[k] for res in v],axis=1) for k in v[0]}
    d['corner']=np.array([np.degrees(2*np.arcsin(np.clip(roughness(W,a,24)[0]/2,0,1))) for a in angles]).T
    return d
def check(d,plan):
    return passed(d)&(d['corner']<=plan['max_corner_deg'])
def fresh(a,b):
    plan=b['plan']; par=np.array(b['best'])[None]
    W=new_field(par)
    p=np.zeros((1,2))
    x,q=independent()
    results={'scale':{},'v1':{},'seeds':{}}
    for scale in plan['scale']:
        lab.profile=lambda v:profile(v)*scale
        try:
            d=values(p,W,x,q,plan['fresh'])
            ok=check(d,plan)
            results['scale'][str(scale)]=dict(record(d),ok=ok[0].tolist())
            print('thickness',scale,'pass',int(ok.sum()),'failed',np.array(plan['fresh'])[~ok[0]].tolist(),flush=True)
        finally:lab.profile=profile
    for name,params in a['candidates'].items():
        p0=np.array(params)[None]
        d=values(p0,field(p0,name),x,q,plan['fresh'])
        results['v1'][name]=dict(record(d),ok=check(d,plan)[0].tolist())
    for run in b['runs']:
        W=new_field(np.array(run['params'])[None])
        d=values(p,W,x,q,plan['fresh'])
        results['seeds'][run['seed']]=dict(summary(d),n=int(check(d,plan).sum()))
    save('fresh.json',results)
    return results
def augment(a,b,results):
    data=json.loads((ROOT/'data.json').read_text(encoding='utf8'))
    plan=b['plan']
    data['refined']={'id':digest(ROOT/'refined.json')[:12],'plan':plan,'seed':b['seed'],'audit':results}
    data['history']['smooth']=[dict(seed=r['seed'],scores=[round(h['score'],6) for h in r['history']],dev=round(r['dev']['score'],5)) for r in b['runs']]
    x,q=grid('mesh')
    p=np.zeros((1,2));W=new_field(np.array(b['best'])[None])
    d=values(p,W,x,q,range(151))
    live=record(d)
    live['ok']=check(d,plan)[0].tolist()
    data['candidates']['smooth']=dict(p=[0.,0.,0.,0.,0.,0.,0.,1.,1.],graph=rounded(W[0]),
                                    mesh=rounded(sample(W,x,q)[0,...,1:]),live=live)
    for name,can in data['candidates'].items():
        if name!='smooth':
            w=np.array(can['graph'])[None]
            can['live']['corner']=[round(float(np.degrees(2*np.arcsin(np.clip(roughness(w,a,24)[0][0]/2,0,1)))),6) for a in range(151)]
            can['live']['ok']=[ok and c<=plan['max_corner_deg'] for ok,c in zip(can['live']['ok'],can['live']['corner'])]
        v=can['live']
        print(name,'@120',{k:round(v[k][120],5) for k in ['area','stretch','volume','corner','flip']},'first fail',next((i for i,g in enumerate(v['ok']) if not g),None),flush=True)
    (ROOT/'viewer_data.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
if __name__=='__main__':
    a,b=locked()
    augment(a,b,fresh(a,b))
