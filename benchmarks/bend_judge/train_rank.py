"""GPU trainer. Run python train_rank.py [--resume] [--output PATH]."""
import sys,os,time,traceback,shutil,argparse,zipfile
from judge import *
parser=argparse.ArgumentParser()
parser.add_argument('--output',type=Path,default=ROOT/'results')
parser.add_argument('--resume',action='store_true')
args=parser.parse_args()
out=args.output.resolve();out.mkdir(exist_ok=True,parents=True)
os.environ['PYTHONUTF8']='1'
STEPS=12000;BATCH=96;SEED=36111
started=time.monotonic()
def log(msg):
    s=time.strftime('%Y-%m-%d %H:%M:%S')+' | '+msg
    print(s,flush=True)
    with (out/'training.log').open('a',encoding='utf8') as f:f.write(s+'\n')
def write(name,txt):
    tmp=out/(name+'.partial')
    tmp.write_text(txt,encoding='utf8')
    tmp.replace(out/name)
def save(name,state):
    tmp=out/(name+'.tmp')
    torch.save(state,tmp)
    tmp.replace(out/name)
def metric(net,seed,count,ood=False):
    net.eval()
    src=Sampler('cuda',seed,ood)
    stats=torch.zeros(6,device='cuda',dtype=torch.float64)
    with torch.inference_mode():
        for i in range(count):
            x,dy=src.batch(BATCH)
            with torch.autocast('cuda',dtype=torch.bfloat16):pred=net(x)
            d=pred[:BATCH]-pred[BATCH:]
            right=d*dy>0
            clear=dy.abs()>=.05
            stats+=torch.stack((right.sum(),clear.sum(),(clear&right).sum(),(~clear&right).sum(),(d*dy==0).sum(),torch.isfinite(d).sum()))
    a,k,g,h,t,finite=stats.tolist();n=count*BATCH
    if finite!=n:raise ValueError('nonfinite logits')
    net.train()
    return dict(pairs=n,accuracy=a/n,clear_count=int(k),clear_accuracy=g/max(1,k),close_accuracy=h/max(1,n-k),ties=int(t))
def main():
    assert torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    torch.cuda.set_per_process_memory_fraction(.38)
    torch.manual_seed(SEED);torch.set_num_threads(2)
    net=Judge().cuda()
    params=sum(p.numel() for p in net.parameters() if p.requires_grad)
    assert 5000000<=params<=6000000
    log(f'GPU={torch.cuda.get_device_name(0)} | torch={torch.__version__} | params={params:,} | batch={BATCH} pairs | planned_steps={STEPS}')
    opt=torch.optim.AdamW(net.parameters(),lr=.00035,weight_decay=.02,fused=True)
    lr=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00035,total_steps=STEPS,pct_start=.05,div_factor=7.,final_div_factor=20.)
    source=Sampler('cuda',SEED+77)
    best=-1.;first=1;best_step=0
    if args.resume:
        state=torch.load(out/'resume.pt',map_location='cpu',weights_only=True)
        net.load_state_dict(state['weights']);opt.load_state_dict(state['opt']);lr.load_state_dict(state['lr'])
        first=state['step']+1;best=state['best'];best_step=state['best_step']
        source.gen.set_state(state['sampler']);torch.cuda.set_rng_state(state['cuda'])
        del state
        log(f'Resuming step={first}')
    elif (out/'best.pt').exists():raise FileExistsError('use --resume or point to a fresh folder')
    def checkpoint(step):
        save('resume.pt',dict(weights=net.state_dict(),opt=opt.state_dict(),lr=lr.state_dict(),step=step,best=best,best_step=best_step,sampler=source.gen.get_state(),cuda=torch.cuda.get_rng_state()))
    old=net.net[0].weight.detach().clone()
    total=torch.zeros((),device='cuda')
    n=0
    for step in range(first,STEPS+1):
        x,diff=source.batch(BATCH)
        opt.zero_grad(set_to_none=True)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            score=net(x)
        ranking=score[:BATCH]-score[BATCH:]
        loss=F.binary_cross_entropy_with_logits(ranking,torch.sigmoid(12*diff))+.0006*score.square().mean()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
        opt.step();lr.step()
        total+=loss.detach();n+=1
        if step==first or step%100==0:
            avg=total.item()/n
            if not math.isfinite(avg):raise ValueError('loss diverged')
            change=(net.net[0].weight.detach()-old).abs().max().item()
            if change==0:raise ArithmeticError('no updates')
            log(f'step={step}/{STEPS} pairs={step*BATCH} loss={avg:.6f} max_weight_change={change:.7g} peak_cuda_MiB={torch.cuda.max_memory_allocated()/1048576:.1f}')
            n=0;total.zero_()
        if step==first or step%500==0:
            val=metric(net,96581,16)
            if val['accuracy']>best:
                best=val['accuracy'];best_step=step
                save('best.pt',dict(weights=net.state_dict(),params=params,step=step,validation=val,version=1))
            checkpoint(step)
            log(f"validation step={step} accuracy={val['accuracy']:.3%} best_step={best_step}")
            write('status.json',json.dumps(dict(status='training',params=params,step=step,validation=val,best_step=best_step,planned=STEPS),indent=2))
        if step%50==0 and (out/'STOP').exists():
            checkpoint(step)
            write('status.json',json.dumps(dict(status='paused',step=step,params=params)))
            log(f'Stopped at step {step} per STOP file.');return
    final=load_judge(out/'best.pt','cuda')
    test=metric(final,155502,64);extra=metric(final,270012,64,True)
    report=dict(status='complete',parameters=params,training_pairs=BATCH*STEPS,steps=STEPS,best_step=best_step,best_validation_accuracy=best,standard_test=test,unseen_thickness=extra,seconds=round(time.monotonic()-started,2))
    write('status.json',json.dumps(report,indent=2))
    txt=['# BendJudge 训练报告','',f'参数量 {params:,}，合成训练样本 {STEPS*BATCH:,} 对，按验证集选择第 {best_step} 步。','',
        '| 测试 | 样本对 | 整体排序准确率 | 差异明显 | 接近的样本 |','|---|---:|---:|---:|']
    for name,r in [('常规比例',test),('额外粗细范围',extra)]:
        txt.append(f"|{name}|{r['pairs']:,}|{r['accuracy']:.2%}|{r['clear_accuracy']:.2%}|{r['close_accuracy']:.2%}|")
    txt+=['','教师代价差绝对值达到 0.05 视为明显。准确率代表与合成几何规则的排序一致性，未经真人偏好或真实角色验证。不能作为三维无穿插证明。']
    write('report.md','\n'.join(txt))
    with zipfile.ZipFile(out/'BendJudge.zip.tmp','w',zipfile.ZIP_DEFLATED) as z:
        for name in ['judge.py','train_rank.py','prior.json','README.md']:
            z.write(ROOT/name,'BendJudge/'+name)
        for name in ['best.pt','report.md','status.json','training.log']:
            z.write(out/name,'BendJudge/'+name)
    (out/'BendJudge.zip.tmp').replace(out/'BendJudge.zip')
    log('COMPLETE '+json.dumps(report))
if __name__=='__main__':
    try:main()
    except Exception:
        log('FAILED '+traceback.format_exc());write('status.json',json.dumps(dict(status='failed',error=traceback.format_exc())));raise

