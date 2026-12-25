"""Build the final experiment data and run additional out-of-grid checks."""
from contact import *
def get():
    a,b=locked()
    c=json.loads((ROOT/'contact_lock.json').read_text(encoding='utf8'))
    if c['source']!=digest(ROOT/'contact.py') or c['parent']!=digest(ROOT/'refined.json'):
        raise ValueError('contact.py or its input changed, recreate the lock')
    W0=new_field(np.array(b['best'])[None])
    W=adjust(W0,np.array(c['params'])[None])
    return a,b,c,W
def build():
    a,b,c,W=get()
    data=json.loads((ROOT/'viewer_data.json').read_text(encoding='utf8'))
    x,q=grid('mesh')
    p=np.zeros((1,2))
    d=values(p,W,x,q,range(151))
    d['anchor']=np.maximum(d['anchor'],np.array([pressure(W,deg) for deg in range(151)]).T)
    live=record(d)
    live['ok']=check(d,b['plan'])[0].tolist()
    data['candidates']['contact']=dict(p=[0.,0.,0.,0.,0.,0.,0.,1.,1.],graph=rounded(W[0]),
                                    mesh=rounded(sample(W,x,q)[0,...,1:]),live=live)
    data['final']={'id':digest(ROOT/'contact_lock.json')[:12],'selected':c['selected'],'runs':len(c['runs']),'audit':{}}
    for name in ('two','helper'):del data['candidates'][name]
    x,q=independent()
    for scale in b['plan']['scale']:
        lab.profile=lambda v:profile(v)*scale
        try:
            d=values(p,W,x,q,b['plan']['fresh'])
            d['anchor']=np.maximum(d['anchor'],np.array([pressure(W,deg) for deg in b['plan']['fresh']]).T)
            ok=check(d,b['plan'])
            data['final']['audit'][str(scale)]=dict(record(d),ok=ok[0].tolist())
            print('scale',scale,'local pass',int(ok.sum()),'peak anchor',round(d['anchor'].max(),4))
        finally:lab.profile=profile
    for angle in [120,135,145,149,150]:
        print(angle,{k:round(live[k][angle],5) for k in ['area','stretch','volume','corner','anchor','flip']})
    (ROOT/'final_data.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
if __name__=='__main__':build()
