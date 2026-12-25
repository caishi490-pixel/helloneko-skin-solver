"""Locked-candidate audit and generation of the static viewer data."""
from solve import *
def audit_lock():
    a=json.loads((ROOT/'lock.json').read_text(encoding='utf8'))
    for k,f in [('spec','spec.json'),('solver','lab.py'),('search','solve.py')]:
        if a[k]!=digest(ROOT/f): raise ValueError(f+' changed; re-run solve.py')
    return a
def passed(d):
    return (d['wrist']<=S['wrist_limit_mm']) & (d['anchor']<=S['anchor_limit_mm']) & (d['tilt']<=S['section_limit_deg']) & (d['area']<=S['section_area_limit']) & (d['stretch']<=S['stretch_limit']) & (d['volume']<=S['volume_limit']) & (d['flip']==0)
def audit():
    a=audit_lock()
    out={'id':digest(ROOT/'lock.json')[:12],'spec':S,'results':{},'stability':{}}
    for name,params in a['candidates'].items():
        p=np.array(params)[None]
        out['results'][name]={}
        for mode in ('train','dev','test','stress'):
            d=evaluate(p,name,mode)
            out['results'][name][mode]=dict(record(d),ok=passed(d)[0].tolist())
            if mode in ['test','stress']:
                print(name,mode,'%s/%s'%(passed(d).sum(),len(S[mode+'_deg'])),{k:round(v,4) for k,v in summary(d).items() if k in ['wrist','tilt','area','stretch','flip','volume']})
    for kind,runs in a['runs'].items():
        out['stability'][kind]=[]
        for run in runs:
            d=evaluate(np.array(run['params'])[None],kind,'test')
            out['stability'][kind].append(dict(seed=run['seed'],passed=int(passed(d).sum()),test=summary(d)))
    save('audit.json',out)
    return out
def prepare(out):
    a=audit_lock()
    x,phi=grid('mesh')
    P=cloud(x,phi)
    data={'x':x.tolist(),'r':rounded(profile(x)),'m':len(phi),'gx':GX.tolist(),'gm':M,
          'stats':out,'candidates':{},'count':a['count']*a['rounds']*len(S['seeds'])*2,'history':{}}
    for kind,runs in a['runs'].items():
        data['history'][kind]=[dict(seed=r['seed'],scores=[round(h['score'],6) for h in r['history']],dev=round(r['dev']['score'],5)) for r in runs]
    for name,params in a['candidates'].items():
        p=np.array(params)[None]
        W=field(p,name)
        assert np.allclose(W.sum(axis=3),1) and W.min()>-1e-9
        full=sample(W,x,phi)[0]
        # Curves use the actual display mesh, not the scoring grid.
        d=evaluate(p,name,'mesh',range(151))
        report={k:np.round(v[0],7).tolist() for k,v in d.items() if k!='score'}
        report['ok']=passed(d)[0].tolist()
        data['candidates'][name]=dict(p=params,graph=rounded(W[0]),mesh=rounded(full[...,1:]),live=report)
        if name in ('base','solve','two','helper'):
            print(name,'mesh@120', {k:round(report[k][120],5) for k in ['area','tilt','flip','volume','stretch']},'first fail',next((i for i,x in enumerate(report['ok']) if not x),None),flush=True)
    (ROOT/'data.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
if __name__=='__main__':
    import sys
    out=audit()
    if '--audit-only' not in sys.argv:prepare(out)
