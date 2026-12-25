// Live cross-section search. This diagnostic is intentionally independent of the stored 3-D verdicts.
(()=>{
const rad=x=>29+13*Math.exp(-(((x+163)/99)**2))+10*Math.exp(-(((x-80)/65)**2))-9/(1+Math.exp(-(x-178)/23));
let a=149,scale=1,prior=null,after=null,busy=false,serial=0;
const xs=Array.from({length:63},(_,i)=>40+2*i);
function prep(x){
 let j=0;while(DATA.gx[j+1]<x)j++;
 return {x,y:rad(x),j,t:(x-DATA.gx[j])/(DATA.gx[j+1]-DATA.gx[j])}
}
const lhs=xs.map(x=>prep(-x)),rhs=xs.map(prep);
const anchors=[-1,1].flatMap(s=>Array.from({length:21},(_,i)=>prep(s*(125+i))));
function measure(params){
 const [amp,center,sigma,tail]=params;
 const c=Math.cos(a*RAD/2),s=Math.sin(a*RAD/2);
 const weights=DATA.gx.map((x,i)=>{
  let u=Math.abs(x),k=u>128?0:u===128?tail:amp*Math.exp(-.5*((u-center)/sigma)**2);
  let [l,r,h]=C.smooth.graph[i][0];return [c+(1-c)*(h*(1-k)+k),s*(r-l)*(1-k)]
 });
 function f({x,y,j,t}){
  const m=weights[j][0]*(1-t)+weights[j+1][0]*t,n=weights[j][1]*(1-t)+weights[j+1][1]*t;
  return [m*x-n*y*scale,n*x+m*y*scale]
 }
 const l=lhs.map(f),r=rhs.map(f);
 let err=0;
 for(let p of anchors){
  let [x,y]=f(p),v=p.y*scale,sgn=Math.sign(p.x);
  err=Math.max(err,Math.hypot(x-(p.x*c-sgn*v*s),y-(v*c+sgn*p.x*s)))
 }
 const gaps=[];let i=1,j=1;
 for(let z=57;z<150;z++){
  while(i<l.length-1&&l[i][1]<z)i++;
  while(j<r.length-1&&r[j][1]<z)j++;
  const at=(curve,k)=>curve[k-1][0]+(curve[k][0]-curve[k-1][0])*(z-curve[k-1][1])/(curve[k][1]-curve[k-1][1]);
  gaps.push(at(r,j)-at(l,i))
 }
 const valid=[l,r].every(v=>v.every((p,i)=>i===0||p[1]>v[i-1][1])&&v[0][1]<=57&&v[v.length-1][1]>=149);
 const gap=Math.min(...gaps),penalty=Math.max(0,1-gap),anchor=Math.max(0,err-4);
 return {params,gap,gaps,err,valid,score:(valid?0:1e5)+penalty*25+anchor*100+amp+.045*err+.003*Math.max(0,gap-1)}
}
function drawTrial(){
 const plot=$('#trialplot'),ctx=plot.getContext('2d'),w=plot.clientWidth,h=plot.clientHeight;
 plot.width=w*2;plot.height=h*2;ctx.scale(2,2);
 const results=after?[prior,after]:[prior],max=Math.ceil(Math.max(5,...results.flatMap(t=>t.gaps))/5)*5,min=Math.floor(Math.min(-5,...results.flatMap(t=>t.gaps))/5)*5;
 const x=v=>39+(v-57)*(w-58)/92,y=v=>12+(max-v)*(h-38)/(max-min);
 ctx.font='11px Consolas,monospace';ctx.textBaseline='middle';ctx.textAlign='right';ctx.fillStyle='#fff2ee';ctx.fillRect(x(57),y(0),x(149)-x(57),y(min)-y(0));
 const skip=max-min>50?10:5;
 for(let k=Math.ceil(min/skip)*skip;k<=max;k+=skip){
  ctx.fillStyle='#6e7e83';ctx.fillText(k,x(57)-7,y(k));
  ctx.strokeStyle=k===0?'#be7363':'#dde6e5';ctx.beginPath();ctx.moveTo(x(57),y(k));ctx.lineTo(x(149),y(k));ctx.stroke()
 }
 ctx.textAlign='center';for(let i=60;i<=140;i+=20)ctx.fillText(i,x(i),h-11);
 ctx.strokeStyle='#00a37b';ctx.setLineDash([4,3]);ctx.beginPath();ctx.moveTo(x(57),y(1));ctx.lineTo(x(149),y(1));ctx.stroke();ctx.setLineDash([]);
 let key='';
 results.forEach((r,i)=>{
  const color=i?'#007969':'#8191a0';ctx.lineWidth=2.5;ctx.strokeStyle=color;ctx.beginPath();
  r.gaps.forEach((g,k)=>k?ctx.lineTo(x(57+k),y(g)):ctx.moveTo(x(57+k),y(g)));ctx.stroke();
  let u=r.gaps.indexOf(r.gap);ctx.fillStyle=color;ctx.beginPath();ctx.arc(x(57+u),y(r.gap),4,0,TAU);ctx.fill();
  key+='<span><i style="--c:'+color+'"></i>'+(i?'搜索后':'搜索前')+'最小间隙 '+r.gap.toFixed(2)+' mm</span>'
 });
 $('#trialKey').innerHTML=key
}
function resetTrial(){
 a=+$('#trialAngle').value;scale=+$('#size').value/100;
 $('#av').textContent=a+'°';$('#sv').textContent=round(scale*100)+'%';
 prior=measure([0,90,20,0]);after=null;drawTrial();
 $('#trialTitle').textContent='等待试算';$('#trialTitle').className='';
 $('#trialText').textContent='起始轮廓的最小间隙为 '+prior.gap.toFixed(2)+' mm。点击“开始试算”，查看本轮能否同时满足两个条件。';
 $('#run').textContent='开始试算'
}
function run(){
 if(busy)return;
 busy=true;const controls=$$('#sandbox button,#sandbox input');controls.forEach(el=>el.disabled=true);
 let seed=((++serial)*1193+a*19+round(scale*100))>>>0;
 function rand(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed+.5)/4294967296}
 const lo=[0,78,10,0],hi=[.125,114,36,.023],start=performance.now();
 let pool=Array.from({length:64},()=>lo.map((v,i)=>v+rand()*(hi[i]-v)));pool[0]=[0,90,20,0];
 let iter=0;
 function step(){
  let scored=pool.map(measure).sort((a,b)=>a.score-b.score);after=scored[0];iter++;
  $('#run').textContent=(iter*64).toLocaleString('en-US')+' / 1,152';
  $('#trialTitle').textContent='第 '+iter+' 轮搜索';$('#trialTitle').className='';
  $('#trialText').textContent='当前间隙 '+after.gap.toFixed(3)+' mm，锚点偏移 '+after.err.toFixed(3)+' mm。';drawTrial();
  if(iter<18){
   pool=pool.map((_,i)=>i?scored[Math.floor(rand()*8)].params.map((v,j)=>Math.min(hi[j],Math.max(lo[j],v+(rand()+rand()+rand()-1.5)*(hi[j]-lo[j])*(.32*.80**iter+.005)))):after.params);
   requestAnimationFrame(step);return
  }
  const pass=after.valid&&after.err<=4&&after.gap>=1;
  $('#trialTitle').textContent=pass?'找到满足两项条件的候选':'本轮没有找到合格候选';
  $('#trialTitle').className=pass?'right':'wrong';
  $('#trialText').textContent='最小间隙 '+after.gap.toFixed(3)+' mm，锚点偏移 '+after.err.toFixed(3)+' mm。共 18 轮，含刷新用时 '+((performance.now()-start)/1000).toFixed(2)+' 秒。'+(!pass?'可调小角度或半径再试。':'仍需单独做三维验收。');
  $('#run').textContent='重新试算';busy=false;controls.forEach(el=>el.disabled=false)
 }
 requestAnimationFrame(step)
}
$('#trialAngle').oninput=$('#size').oninput=resetTrial;$('#run').onclick=run;
$$('[data-case]').forEach(btn=>btn.onclick=()=>{const [a,s]=btn.dataset.case.split(',');$('#trialAngle').value=a;$('#size').value=s;resetTrial();run()});
resetTrial();window.addEventListener('resize',drawTrial)
})();
