"""Run the fixed CPU search and lock all candidates prior to final testing."""
from lab import *
import hashlib

def rounded(v):
    return np.asarray(v).round(9).tolist()
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def record(d):
    return {k:rounded(v[0]) for k,v in d.items()}
def save(name,data):
    (ROOT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def main():
    count,rounds=64,10
    runs={}
    candidates={'rigid':BASE.tolist(),'hard':BASE.tolist(),'base':BASE.tolist(),
                'helper':np.r_[BASE[:7],1.,1.].tolist()}
    for name in ('two','solve'):
        runs[name]=[]
        for seed in S['seeds']:
            start=time.perf_counter()
            val=search(seed,name=='solve',count,rounds)
            p=np.asarray(val['params'])[None]
            val['dev']=record(evaluate(p,'solve','dev'))
            val['train']=record(evaluate(p,'solve','train'))
            runs[name].append(val)
            print(name,seed,'train',round(val['train']['score'],4),'dev',round(val['dev']['score'],4),'seconds',round(time.perf_counter()-start,3),flush=True)
        candidates[name]=min(runs[name],key=lambda v:v['dev']['score'])['params']
        print(name,np.asarray(candidates[name]).round(3))
    save('lock.json',dict(spec=digest(ROOT/'spec.json'),solver=digest(ROOT/'lab.py'),
         search=digest(ROOT/'solve.py'),count=count,rounds=rounds,runs=runs,keys=KEYS,candidates=candidates))
    print('Locked candidates',digest(ROOT/'lock.json')[:12])
if __name__=='__main__':main()
