'use strict';
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const RAD=Math.PI/180,TAU=Math.PI*2,C=DATA.candidates,round=Math.round;
const labels={rigid:"整臂冻结",hard:"肘部硬切",base:"双骨扩散",solve:"初版搜索",smooth:"平滑扩散",contact:"接触修正"};
const caps={rigid:"所有顶点都跟随上臂，前臂保持原位",hard:"前臂能到位，权重在肘部骤变",base:"只在上臂和前臂之间过渡",solve:"加入半角辅助骨，还没限制折角",smooth:"限制折角，尚未修正深弯时的接触",contact:"沿肘内侧重新分配辅助骨权重"};
const modes=[['rigid','hard'],['base','solve','smooth'],['contact']];
const colors=['#748493','#c67635','#008570'];
const groups=[[70,123,224],[243,145,69],[19,179,145]];
const ids=['rigid','base','contact'];let deg=120,mode='weights',bones=false,zoom=false,yaw=0,pitch=0;
let rule='all',moving=false,clock=0,direction=1,needs=false,dragging=false;
const legs=['A','B','C'];
const playIcon='<svg viewBox="0 0 24 24" width="20" height="20" fill="white"><path d="M7 4l13 8-13 8z"/></svg>';
const stopIcon='<svg viewBox="0 0 24 24" width="19" height="19" fill="white"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>';
const rows=[['wrist','腕心偏移'],['area','截面积最大偏差'],['corner','最大折角'],['hits','相交面片对']];
const limits={wrist:3,anchor:4,tilt:8,area:.22,stretch:.30,volume:.25,flip:0,corner:35,hits:0};
const desc={wrist:'腕心未到位',anchor:'锚点偏移',tilt:'肘心偏转',area:'截面变形',stretch:'拉伸过大',volume:'体积变化',flip:'局部翻转',corner:'折角过大',hits:'表面相交'};
function active(k){return k==='hits'?rule==='all':['tilt','wrist','anchor'].includes(k)?rule!=='geo':true}
function fail(k,v){return active(k)&&v>limits[k]+1e-8}
function fails(id){const rec=C[id].live;return Object.keys(limits).filter(k=>fail(k,rec[k][deg]))}
const fmt=(k,v)=>k==='hits'?String(v):k==='wrist'||k==='anchor'?v.toFixed(1)+' mm':k==='corner'?v.toFixed(1)+'°':(v*100).toFixed(1)+'%';
function panel(i){
 let sel=modes[i].length===1?'<strong>'+labels[ids[i]]+'</strong>':'<select aria-label="更换'+legs[i]+'组绑定" id="sel'+i+'">'+modes[i].map(id=>'<option value="'+id+'">'+labels[id]+'</option>').join('')+'</select>';
 return '<article class="panel"><div class="pane"><div class="panhead"><div><span class="mark">'+legs[i]+'</span>'+sel+'</div><span id="s'+i+'" class="pill"></span></div><canvas class="viewport" id="v'+i+'" aria-label="'+legs[i]+'组手臂，可拖动旋转"></canvas><div class="cap" id="cap'+i+'"></div></div><div class="readings">'+rows.map(([k,l])=>'<div class="read"><span>'+l+'</span><b id="'+k+i+'"></b></div>').join('')+'</div></article>'}
$('#panels').innerHTML=ids.map((_,i)=>panel(i)).join('');
const views=$$('.viewport');
const n=DATA.x.length,m=DATA.m,N=n*m;
const rest=new Float64Array(N*3),points=[];
for(let i=0;i<n;i++)for(let j=0;j<m;j++){
 const k=(i*m+j)*3,a=j*TAU/m;rest[k]=DATA.x[i];rest[k+1]=DATA.r[i]*Math.cos(a);rest[k+2]=.89*DATA.r[i]*Math.sin(a)
}
for(let i=0;i<DATA.gx.length;i++)for(let j=0;j<=DATA.gm;j++){
 const a=TAU*j/DATA.gm, r=j===DATA.gm?0:DATA.gr[i];points.push([DATA.gx[i],r*Math.cos(a),.89*r*Math.sin(a),i,j])
}
const faces=[];
for(let i=0;i<n-1;i++)for(let j=0;j<m;j++){
 let a=i*m+j,b=i*m+(j+1)%m;
 faces.push(a,b,b+m,a,b+m,a+m)
}
for(let j=1;j<m-1;j++)faces.push(0,j+1,j,N-m,N-m+j,N-m+j+1);
const verts=new Float32Array(N*3),rgb=new Float32Array(N*3),touched=new Uint8Array(N);
function raster(ctx,w,h){
 const img=ctx.createImageData(w,h),pix=img.data,zbuf=new Float32Array(w*h);zbuf.fill(-1e6);
 for(let k=0;k<faces.length;k+=3){
  const a=faces[k]*3,b=faces[k+1]*3,c=faces[k+2]*3;
  const x=verts[a],y=verts[a+1],dx=verts[b]-x,dy=verts[b+1]-y,ex=verts[c]-x,ey=verts[c+1]-y,det=dx*ey-ex*dy;
  if(Math.abs(det)<.00001)continue;
  const x0=Math.max(0,Math.ceil(x+Math.min(0,dx,ex))),x1=Math.min(w-1,Math.floor(x+Math.max(0,dx,ex)));
  const y0=Math.max(0,Math.ceil(y+Math.min(0,dy,ey))),y1=Math.min(h-1,Math.floor(y+Math.max(0,dy,ey)));
  const ux=ey/det,uy=-ex/det,vx=-dy/det,vy=dx/det;
  for(let iy=y0;iy<=y1;iy++){
   let u=(x0-x)*ux+(iy-y)*uy,v=(x0-x)*vx+(iy-y)*vy;
   for(let ix=x0;ix<=x1;ix++,u+=ux,v+=vx){
    if(u<-.00001||v<-.00001||u+v>1.00001)continue;
    const t=1-u-v,z=t*verts[a+2]+u*verts[b+2]+v*verts[c+2],px=iy*w+ix;
    if(z<=zbuf[px])continue;
    zbuf[px]=z;let j=px*4;
    pix[j]=t*rgb[a]+u*rgb[b]+v*rgb[c];pix[j+1]=t*rgb[a+1]+u*rgb[b+1]+v*rgb[c+1];pix[j+2]=t*rgb[a+2]+u*rgb[b+2]+v*rgb[c+2];pix[j+3]=255;
   }
  }
 }
 ctx.putImageData(img,0,0)
}
function viewport(canvas,id){
 const d=C[id],ctx=canvas.getContext('2d'),w0=canvas.clientWidth,h0=canvas.clientHeight;
 if(!w0||!h0)return;
 const dpr=moving||dragging?1:Math.min(2.5,Math.max(1.75,devicePixelRatio));
 const w=round(w0*dpr),h=round(h0*dpr);canvas.width=w;canvas.height=h;
 const a=deg*RAD,cs=Math.cos(a),sn=Math.sin(a),hc=Math.cos(a/2),hs=Math.sin(a/2);
 const ca=Math.cos(yaw),sa=Math.sin(yaw),cb=Math.cos(pitch),sb=Math.sin(pitch);
 function rot(x,y,z){const t=ca*z-sa*x;return [ca*x+sa*z,cb*y-sb*t,cb*t+sb*y]}
 function pose(x,y,z,l,g){
  const co=1+l*(cs-1)+g*(hc-1),si=l*sn+g*hs;
  return rot(x*co-y*si,x*si+y*co,z)
 }
 let wrist=rot(260*cs,260*sn,0),lo=wrist[0],hi=lo,bot=wrist[1],top=bot;
 for(let i=0;i<n;i++)for(let j=0;j<m;j++){
  const k=(i*m+j)*3,t=d.mesh[i][j];
  const p=pose(rest[k],rest[k+1],rest[k+2],t[0],t[1]);
  verts[k]=p[0];verts[k+1]=p[1];verts[k+2]=p[2];
  lo=Math.min(lo,p[0]);hi=Math.max(hi,p[0]);bot=Math.min(bot,p[1]);top=Math.max(top,p[1]);
 }
 const scale=zoom?Math.min(w/275,h/204):Math.min(w*.87/Math.max(1,hi-lo),h*.83/Math.max(1,top-bot),w/390);
 const ox=w*.5-(zoom?-22:(hi+lo)*.5)*scale,oy=h*.5+(zoom?33:(bot+top)*.5)*scale;
 const project=v=>[ox+v[0]*scale,oy-v[1]*scale];
 const target=project(wrist),origin=[ox,oy];
 function line(a,b,color,width=1,dash=[]){ctx.beginPath();ctx.setLineDash(dash.map(x=>x*dpr));ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);ctx.strokeStyle=color;ctx.lineWidth=width*dpr;ctx.stroke();ctx.setLineDash([])}
 function dot(p,r,c,stroke){ctx.beginPath();ctx.arc(p[0],p[1],r*dpr,0,TAU);ctx.fillStyle=c;ctx.fill();if(stroke){ctx.lineWidth=1.15*dpr;ctx.strokeStyle=stroke;ctx.stroke()}}
 touched.fill(0);for(let k of d.hitids[deg])touched[k]=1;
 if(mode!=='points'){
  for(let i=0;i<n;i++)for(let j=0;j<m;j++){
    const id=i*m+j,k=id*3,l=(i*m+(j+m-1)%m)*3,r=(i*m+(j+1)%m)*3,u=i===0?k:k-3*m,v=i===n-1?k:k+3*m;
    const ax=verts[r]-verts[l],ay=verts[r+1]-verts[l+1],az=verts[r+2]-verts[l+2];
    const bx=verts[v]-verts[u],by=verts[v+1]-verts[u+1],bz=verts[v+2]-verts[u+2];
    let nx=ay*bz-az*by,ny=az*bx-ax*bz,nz=ax*by-ay*bx;
    const sz=Math.sqrt(nx*nx+ny*ny+nz*nz)||1;nx/=sz;ny/=sz;nz/=sz;
    const light=.65+.39*Math.max(0,-.29*nx+.55*ny+.78*nz)+.07*ny;
    const spec=35*Math.pow(Math.max(0,-.14*nx+.38*ny+.91*nz),23)+10*Math.pow(1-Math.abs(nz),3);
    const [fore,guide]=d.mesh[i][j];
    for(let c=0;c<3;c++){
     const base=touched[id]?[245,48,68][c]:mode==='clay'?[182,197,204][c]:groups[0][c]*(1-fore-guide)+groups[1][c]*fore+groups[2][c]*guide;
     rgb[k+c]=base*light+spec;
    }
  }
  for(let k=0;k<verts.length;k+=3){verts[k]=ox+verts[k]*scale;verts[k+1]=oy-verts[k+1]*scale}
  raster(ctx,w,h)
 }else{
   const list=points.map(([x,y,z,i,j])=>{const wt=d.graph[i][j];return [pose(x,y,z,wt[1],wt[2]),wt,j]});
   list.sort((a,b)=>a[0][2]-b[0][2]);
   for(let [p,t,j] of list){
     const c=groups[0].map((_,k)=>round(groups[0][k]*t[0]+groups[1][k]*t[1]+groups[2][k]*t[2]));
     ctx.globalAlpha=p[2]<-3?.32:.88;
     dot(project(p),j===DATA.gm?1.2:zoom?2.8:1.9,j===DATA.gm?'#24323e':'rgb('+c.join(',')+')');
   }
   ctx.globalAlpha=1
 }
 if(id==='rigid'&&deg>1){
  const tip=project(rot(260,0,0));
  line(origin,target,'#6f888a',1.3,[5,4]);
  line(tip,target,'#bc503cc0',1.3,[3,4]);
  dot(tip,3.3,'white','#ad4228');
 }
 if(bones){
   const start=project(rot(-300,0,0)),aux=project(rot(55*hc,55*hs,0));
   for(const p of [start,target]){line(origin,p,'#19344599',3.6);line(origin,p,'#fffffff0',1.6)}
   if(d.p[7]>0){line(origin,aux,'#073c35',3);line(origin,aux,'#6dffca',1.8);dot(aux,2.5,'#94f7d1','#124636')}
   dot(origin,4,'white','#234354');dot(start,3.4,'white','#234354')
 }
 if(!zoom){
   const [tx,ty]=target,s=dpr*9;
   dot(target,6.3,'#ffffffef','#b83223');
   line([tx-s,ty],[tx+s,ty],'#ba3924',1.25);line([tx,ty-s],[tx,ty+s],'#ba3924',1.25)
 }
}
function plot(){
 const c=$('#plot'),ctx=c.getContext('2d'),k=$('#graphMode').value;
 const w=c.clientWidth,h=c.clientHeight,ratio=2;c.width=w*ratio;c.height=h*ratio;ctx.scale(ratio,ratio);
 const x0=45,x1=w-16,y0=18,y1=h-30;
 const x=a=>x0+(x1-x0)*a/150;
 const max=Math.max(limits[k],...ids.map(id=>Math.max(...C[id].live[k])),.01)*1.1,y=v=>y1-(y1-y0)*v/max;
 ctx.font='11px Consolas,monospace';ctx.textBaseline='middle';
 for(let i=0;i<=4;i++){
  const v=max*i/4,yp=y(v);
  ctx.fillStyle='#667c82';ctx.textAlign='right';
  ctx.fillText(k==='hits'?round(v):fmt(k,v).replace(' mm','').replace('.0%','%'),x0-7,yp);
  ctx.beginPath();ctx.strokeStyle='#e4ebea';ctx.moveTo(x0,yp);ctx.lineTo(x1,yp);ctx.stroke()
 }
 ctx.textAlign='center';for(let i=0;i<=150;i+=30)ctx.fillText(i+'°',x(i),y1+16);
 if(limits[k]){
  ctx.setLineDash([4,4]);ctx.strokeStyle='#cd715f';ctx.beginPath();ctx.moveTo(x0,y(limits[k]));ctx.lineTo(x1,y(limits[k]));ctx.stroke();ctx.setLineDash([])
 }
 ctx.lineWidth=1;ctx.strokeStyle='#819a9c';ctx.beginPath();ctx.moveTo(x(deg),y0);ctx.lineTo(x(deg),y1);ctx.stroke();
 ids.forEach((id,i)=>{
   let vs=C[id].live[k];ctx.beginPath();ctx.lineWidth=2.3;ctx.strokeStyle=colors[i];
   vs.forEach((v,a)=>a?ctx.lineTo(x(a),y(v)):ctx.moveTo(x(a),y(v)));ctx.stroke();
   ctx.beginPath();ctx.fillStyle=colors[i];ctx.arc(x(deg),y(vs[deg]),4,0,TAU);ctx.fill();ctx.lineWidth=1.25;ctx.strokeStyle='white';ctx.stroke()
 });
 $('#plotkey').innerHTML=ids.map((id,i)=>'<span><i style="--c:'+colors[i]+'"></i>'+legs[i]+' '+labels[id]+'　'+fmt(k,C[id].live[k][deg])+'</span>').join('');
 $('#chartnote').textContent=(k==='hits'?'曲线表示 Blender 检出的非相邻相交面片对数。':'虚线为实验阈值 '+fmt(k,limits[k])+'。')+'点击曲线可定位角度。'
}
function render(){
 needs=false;$('#deg').textContent=deg+'°';$('#angle').value=deg;
 $$('.quick button').forEach(btn=>btn.classList.toggle('sel',parseInt(btn.textContent)===deg));
 for(let i=0;i<3;i++){
   const id=ids[i],v=C[id].live,e=fails(id);
   const s=$('#s'+i);s.className='pill'+(e.length?' bad':'');
   s.textContent=e.length?desc[e[0]]:'通过';
   $('#cap'+i).textContent=mode==='points'?'533 个代理点 · '+labels[id]:caps[id];
   for(const [k] of rows){const el=$('#'+k+i);el.textContent=fmt(k,v[k][deg]);el.className=fail(k,v[k][deg])?'warn':''}
   viewport(views[i],id)
 }
 let title='同一份目标',text='调整角度，比较各组的腕心、截面和轮廓。';
 if(deg===0){title='静止姿态';text='三种绑定的静止外形相同，弯起来才能判断权重。'}
 else if(rule==='geo'&&ids[0]==='rigid'){title='冻结也能过关';text='A 组局部形变为零，腕心却偏离目标 '+fmt('wrist',C.rigid.live.wrist[deg])+'。把运动目标加回来试试。'}
 else if(deg===150){title=rule==='all'?'C 组也有极限':'漏掉了穿插';text='C 组局部形变和运动都合格，但此时 Blender 检出了 '+C.contact.live.hits[deg]+' 对相交面片。'}
 else if(ids[1]==='smooth'&&deg>=144){title='接触修正生效';text='同样的半角辅助骨，重新分配内侧权重后，C 组在这个角度没有检出相交。'}
 else if(ids[0]==='hard'&&C.hard.live.hits[deg]>0){title='到位仍有穿插';text='A 组腕心到位，肘部却出现了 '+C.hard.live.hits[deg]+' 对相交面片。'}
 else if(ids[1]==='solve'&&C.solve.live.corner[deg]>35){title='折角暴露了问题';text='第一版通过了部分局部检查，内侧折角仍达 '+fmt('corner',C.solve.live.corner[deg])+'。'}
 else if(ids[1]==='base'&&deg>=78){title='B、C 腕心均到位';text='B 与 C 的最大截面积偏差分别为 '+fmt('area',C.base.live.area[deg])+' 和 '+fmt('area',C.contact.live.area[deg])+'。'}
 else if(ids[0]==='rigid'){title='几何损失为零';text='A 组保持原形，腕心却偏了 '+fmt('wrist',C.rigid.live.wrist[deg])+'。'}
 $('#result').className='result'+(deg===150?' alert':'');
 $('#result').innerHTML='<strong>'+title+'</strong><span>'+text+'</span><span class="tip">拖动模型旋转视角</span>';
 plot()
}
function schedule(){if(!needs){needs=true;requestAnimationFrame(render)}}
function stop(){moving=false;$('#play').innerHTML=playIcon;$('#play').setAttribute('aria-label','播放')}
function change(d){stop();deg=Math.max(0,Math.min(150,round(d)));schedule()}
function animate(t){
 if(!moving)return;
 const delta=Math.min(100,t-clock);
 if(delta>=30){
  clock=t;deg+=direction*Math.max(1,round(delta*.036));
  if(deg<=0||deg>=150){deg=Math.min(150,Math.max(0,deg));direction*=-1}
  schedule()
 }
 requestAnimationFrame(animate)
}
$('#play').onclick=()=>{if(moving){stop();schedule();return}moving=true;clock=performance.now();direction=deg===150?-1:1;$('#play').innerHTML=stopIcon;$('#play').setAttribute('aria-label','暂停');requestAnimationFrame(animate)};
$('#angle').oninput=e=>change(+e.target.value);
$('#judge').onchange=e=>{rule=e.target.value;schedule()};
$('#graphMode').onchange=plot;
$('#plot').onclick=e=>change((e.offsetX-45)/($('#plot').clientWidth-61)*150);
$$('.quick button').forEach(b=>b.onclick=()=>change(parseInt(b.textContent)));
for(let i of [0,1])$('#sel'+i).onchange=e=>{ids[i]=e.target.value;schedule()};
$$('[data-mode]').forEach(btn=>btn.onclick=()=>{
 mode=btn.dataset.mode;
 $$('[data-mode]').forEach(el=>{el.classList.toggle('on',el===btn);el.setAttribute('aria-pressed',el===btn)});
 $('#legend').style.opacity=mode==='clay'?.5:1;schedule()
});
$('#zoom').onclick=()=>{zoom=!zoom;$('#zoom').classList.toggle('active',zoom);$('#zoom').setAttribute('aria-pressed',zoom);schedule()};
$('#bones').onclick=()=>{bones=!bones;$('#bones').classList.toggle('active',bones);$('#bones').setAttribute('aria-pressed',bones);schedule()};
$('#reset').onclick=()=>{
 yaw=pitch=0;if(zoom)$('#zoom').click();if(bones)$('#bones').click();
 $('[data-mode=weights]').click();$('#judge').value=rule='all';$('#graphMode').value='area';
 for(let i of [0,1])$('#sel'+i).value=ids[i]=modes[i][0];change(120)
};
for(const canvas of views){
 let ox,oy;
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);dragging=true;ox=e.clientX;oy=e.clientY};
 canvas.onpointermove=e=>{if(!canvas.hasPointerCapture(e.pointerId))return;yaw+=(e.clientX-ox)*.011;pitch=Math.max(-1.5,Math.min(1.5,pitch+(e.clientY-oy)*.011));ox=e.clientX;oy=e.clientY;schedule()};
 canvas.onlostpointercapture=()=>{dragging=false;schedule()};
 canvas.ondblclick=()=>{yaw=pitch=0;schedule()}
}
$('#about').onclick=()=>{$('#notes').open=true};
$('#save').onclick=()=>{
 let lines=['vertex,x_mm,y_mm,z_mm,Upper,Forearm,Guide'];
 for(let i=0;i<n;i++)for(let j=0;j<m;j++){
  const k=i*m+j,[l,g]=C.contact.mesh[i][j];lines.push([k,...rest.subarray(k*3,k*3+3),Math.max(0,1-l-g).toFixed(9),l,g].join(','))
 }
 const url=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/csv'}));const a=document.createElement('a');a.href=url;a.download='ElbowLab-C.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)
};
const angles=DATA.refined.plan.fresh;
$('#scale').innerHTML=['0.85','1.0','1.15'].map((s,i)=>{
 const ok=DATA.final.audit[s].ok;const hits=angles.map(a=>s==='1.0'?C.contact.live.hits[a]:DATA.check.thickness[s][a]);
 const count=ok.filter((v,k)=>v&&!hits[k]).length;
 return '<tr><td>'+['缩小 15%','原始尺寸','加粗 15%'][i]+'</td><td>'+ok.filter(Boolean).length+' / 14</td><td class="'+(count===14?'right':'wrong')+'">'+count+' / 14</td></tr>'
}).join('');
$('#scaleText').textContent='加粗后，147° 时腕心仍能到位，局部形变也合格。独立检查发现了 '+DATA.check.thickness['1.15']['147']+' 对相交面片。';
$('#counts').textContent='三轮分别评估 '+DATA.count.toLocaleString('en-US')+'、8,000 和 5,760 次候选评估，包含精英保留与重复候选。A、B 两组的下拉菜单可横向复核不同阶段。';
$('#verification').textContent='Blender '+DATA.check.version+' 对 6 组模型从 0° 到 150° 逐度求值。与 CPU 参考计算的最大顶点偏差为 '+DATA.check.maxmm.toFixed(6)+' mm。原尺寸 C 组从 0° 到 149° 的所有整数角度均未检出表面相交。粗细复测使用 '+angles.join('°、')+'°。';
$('#lock').textContent='RUN / '+DATA.final.id;
window.addEventListener('resize',schedule);stop();render();
