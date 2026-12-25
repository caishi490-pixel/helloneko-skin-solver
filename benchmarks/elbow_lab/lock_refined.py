from refine import *
PLAN={
  "train":[60,105,120,135],"dev":[35,80,113,131,139],
  "fresh":[12,27,51,68,82,97,109,117,123,128,133,137,142,147],
  "scale":[.85,1.,1.15],"seeds":[1937,3187,7087,8923,2237],"population":64,"generations":25,
  "max_corner_deg":35.0,"sweep":"0..150 inclusive, actual mesh, 1 degree steps",
  "note":"新姿态为锁定后复测。初版 135 与 145 已查看，不能作为盲测。粗细迁移沿用同一权重。"
}
def run():
    a=audit_lock()
    candidates=[]
    for seed in PLAN['seeds']:
        r=evolve(seed,PLAN['generations'],PLAN['population'],PLAN['train'])
        p=np.array(r['params'])[None]
        r['dev']=record(assessment(p,PLAN['dev'],'dev'))
        candidates.append(r)
        print('seed',seed,'dev',round(r['dev']['score'],5),'peak',round(r['dev']['corner'][0],2),flush=True)
    best=min(candidates,key=lambda v:v['dev']['score'])
    print('selected',best['seed'])
    out=dict(plan=PLAN,source=digest(ROOT/'refine.py'),protocol=digest(ROOT/'lock_refined.py'),
             parent=digest(ROOT/'lock.json'),best=best['params'],seed=best['seed'],runs=candidates)
    save('refined.json',out)
if __name__=='__main__':run()
