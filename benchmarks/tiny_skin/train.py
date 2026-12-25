"""Launch with a CUDA build of PyTorch. No downloads."""
from skin import *
import torch, time, sys, traceback, shutil, zipfile, os
from torch import nn
start=time.perf_counter()
out=Path(sys.argv[1]).absolute() if len(sys.argv)>1 else BASE.parent/'deliver'
out.mkdir(exist_ok=True,parents=True)
def say(s):
    line=f'{time.perf_counter()-start:.1f}s  {s}'
    print(line,flush=True)
    with (out/'TinySkin-log.txt').open('a',encoding='utf-8') as f:f.write(line+'\n')
def npz(name,**data):
    tmp=BASE/(name+'.partial.npz')
    np.savez(tmp,**data)
    tmp.replace(BASE/(name+'.npz'))
    shutil.copyfile(BASE/(name+'.npz'),out/(name+'.npz'))
def save_net(model,name,**meta):
    for i,layer in enumerate([m for m in model if isinstance(m,nn.Linear)]):
        meta['w'+str(i)]=layer.weight.detach().cpu().numpy()
        meta['b'+str(i)]=layer.bias.detach().cpu().numpy()
    npz(name,**meta)
def run():
    assert torch.cuda.is_available(),'CUDA required'
    torch.set_num_threads(2);torch.manual_seed(2112)
    device=torch.device('cuda:0')
    say(f'GPU {torch.cuda.get_device_name(0)} | torch {torch.__version__} | CUDA {torch.version.cuda}')
    train=cases(8192,151);val=cases(1024,237);test=cases(1024,359)
    mean=features(train).mean(0);std=features(train).std(0).clip(1e-6)
    fx=lambda d:(features(d)-mean)/std
    def tensor(x):return torch.tensor(x,device=device,dtype=torch.float32)
    x,y=tensor(fx(train)),tensor(teacher(train)/.05)
    vx,vy=tensor(fx(val)),tensor(teacher(val)/.05)
    say('8192 synthetic training arms, 1024 validation, 1024 held out. 18 input features -> 12 guide corrections.')
    # Conditional denoising: discrete variance-preserving process with 32 noise levels.
    T=32
    alpha=torch.cos((torch.arange(1,T+1,device=device)/T)*1.562)**2
    def cond(z,xx,t):
        a=alpha[t,None]
        return torch.cat((z,xx,a.sqrt(),(1-a).sqrt()),1)
    models={}
    for diffusion,steps,width in [(False,4200,32),(True,10800,64)]:
        name='tiny_denoiser' if diffusion else 'tiny_mlp'
        net=nn.Sequential(nn.Linear(32 if diffusion else 18,width),nn.SiLU(),nn.Linear(width,width),nn.SiLU(),nn.Linear(width,12)).to(device)
        say(f'{name} | {sum(w.numel() for w in net.parameters())} params | {next(net.parameters()).device} | {steps} steps')
        opt=torch.optim.AdamW(net.parameters(),lr=.003,weight_decay=.0001,fused=True)
        sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,steps,eta_min=.00008)
        best=float('inf');state=None
        before=net[0].weight.detach().clone()
        if diffusion:
            vt=torch.arange(len(val),device=device)%T;va=alpha[vt,None]
            vind=cond(vy*va.sqrt()+torch.randn_like(vy)*(1-va).sqrt(),vx,vt)
        else:vind=vx
        for step in range(1,steps+1):
            ids=torch.randint(len(train),(512,),device=device)
            xx=x[ids];yy=y[ids]
            if diffusion:
                t=torch.randint(T,(len(ids),),device=device)
                a=alpha[t,None]
                xx=cond(yy*a.sqrt()+torch.randn_like(yy)*(1-a).sqrt(),xx,t)
            opt.zero_grad(set_to_none=True)
            pred=net(xx)
            loss=((pred-yy)**2*(1+2*yy.clamp(0,1))).mean()
            loss.backward();opt.step();sched.step()
            if step==1 or step%300==0 or step==steps:
                with torch.no_grad():
                    vl=float(torch.mean((net(vind)-vy)**2).item())
                    assert np.isfinite(vl)
                    if vl<best:
                        best=vl;state={k:v.detach().clone() for k,v in net.state_dict().items()}
                        save_net(net,name,mean=mean,std=std,step=step,val_mse=vl,alpha=alpha.cpu().numpy(),scale=.05)
                    delta=(net[0].weight-before).abs().max().item()
                    assert delta>0
                    say(f'{name} step {step}/{steps} loss={loss.item():.7g} validation_mse={vl:.7g} max_weight_change={delta:.6g} cuda_mb={torch.cuda.memory_allocated()/1048576:.1f}')
        net.load_state_dict(state);models[name]=net.eval()
    tx=tensor(fx(test))
    with torch.no_grad():
        pred=models['tiny_mlp'](tx).cpu().numpy()*.05
        # DDIM, 8 samples per unseen shape. Choose by a CPU clearance proxy.
        xx=tx.repeat(8,1);z=torch.randn((len(xx),12),device=device)
        for i in range(T-1,-1,-1):
            tt=torch.full((len(xx),),i,device=device,dtype=torch.long)
            clean=models['tiny_denoiser'](cond(z,xx,tt)).clamp(0,3.6)
            eps=(z-alpha[i].sqrt()*clean)/(1-alpha[i]).sqrt()
            z=clean if i==0 else alpha[i-1].sqrt()*clean+(1-alpha[i-1]).sqrt()*eps
        samples=z.cpu().numpy().reshape(8,len(test),12)*.05
    gap,gain,lever=diagram(test)
    exact=teacher(test)
    fixed=np.broadcast_to(qold,exact.shape)
    linear=np.column_stack((fx(test),np.ones(len(test))))@np.linalg.lstsq(np.column_stack((fx(train),np.ones(len(train)))),teacher(train),rcond=None)[0]
    samples=np.stack([limit(t,lever) for t in samples])
    cost=100*np.maximum(0,1.-(gap+samples*gain).min(2))+np.linalg.norm(samples,axis=2)
    best=samples[cost.argmin(0),np.arange(len(test))]
    pred=limit(pred,lever)
    assert np.max(np.abs(predict(test)-pred))<.0001
    assert np.max(np.abs(field(pred[0]).sum(-1)-1))<1e-6
    candidates={'旧权重':fixed,'线性回归':limit(linear,lever),'小型 MLP':pred,'条件扩散单次':samples[0],'条件扩散八选一':best,'MLP 加 CPU 修正':predict(test,repair=True),'教师规则':exact}
    report=['# TinySkin 训练报告','','目标是模仿合成手臂的局部辅助骨权重修正。测试集有 1,024 条未参与训练和选模的合成手臂。','',
    '|方法|与教师权重系数的平均绝对误差|满足间隙和锚点近似约束的样本|','|---|---:|---:|']
    metrics={}
    for name,q in candidates.items():
        ok=((gap+q*gain).min(1)>=1)&(q[:,-1]*lever[:,-1]<=4)&((.375*q[:,-2]+.625*q[:,-1])*lever[:,-1]<=4)
        mae=float(abs(q-exact).mean())
        metrics[name]=dict(mae=mae,passed=int(ok.sum()),n=len(ok))
        report.append(f'|{name}|{mae:.6f}|{ok.sum()} / {len(ok)}|')
    report+=['','这里按对应截面在弯曲角平分线方向的投影计算间隙，锚点为近似上界。仅检查 12 个位置，不能当作三维无穿插证明。','',
    '两个网络各自按验证集最低误差保存。扩散模型使用 32 步条件去噪，八选一另用 CPU 评分。网络继承上一版的三骨结构，只预测局部修正量。','',
    '解压源码后运行 python skin.py 可通过 NumPy 用 MLP 生成示例点云权重。完整重训使用已装 CUDA 版 PyTorch 的 Python 运行 python train.py。','',
    '输入依次为上臂与前臂的长度倍率、目标屈肘角、半径倍率、两处肌腹增量、肘部增量、两侧粗细差、两段肌腹位置偏移。角度单位为度，距离为毫米。输出 41 × 13 × 3 的代理点权重。']
    (out/'TinySkin-report.md').write_text('\n'.join(report),encoding='utf8')
    (BASE/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf8')
    np.savez_compressed(BASE/'heldout.npz',shapes=test,teacher=exact,mlp=pred,ddim_selected=best,hybrid=predict(test,repair=True))
    with zipfile.ZipFile(out/'TinySkin.zip','w',compression=zipfile.ZIP_DEFLATED) as f:
        for n in ['train.py','skin.py','prior.json','tiny_mlp.npz','tiny_denoiser.npz','metrics.json','heldout.npz']:
            f.write(BASE/n,'TinySkin/'+n)
        f.write(out/'TinySkin-report.md','TinySkin/README.md')
    say('COMPLETE | TinySkin.zip + TinySkin-report.md')
if __name__=='__main__':
    try: run()
    except Exception:
        say('FAILED\n'+traceback.format_exc());raise
