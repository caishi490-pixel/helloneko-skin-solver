<!doctype html><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1">
<title>软行 / 五圈截面实验</title>
<style>
body{margin:0 auto;padding:3vw;max-width:1120px;background:#10151f;color:#edf1fa;font:15px/1.65 system-ui}small,b{color:#70dfce}h1{font-size:27px;margin:3px 0}main{display:grid;grid-template-columns:1fr 310px;gap:24px}article,aside{background:#192231;border-radius:16px;padding:17px}canvas{width:100%;display:block;touch-action:none;cursor:grab}input[type=range]{width:100%;accent-color:#69d2c1}label{display:block;margin:12px 0}output{float:right;font-family:monospace;color:#ffca73}button,select{background:#29384e;color:white;padding:9px 14px;border:none;border-radius:6px;cursor:pointer}button:hover{background:#416385}button:first-of-type{background:#21645e}p,footer{color:#b8c5d8}section{display:flex;gap:10px}svg{width:100%;display:block;border-radius:7px}figure{margin:0;flex:1}figcaption{font-size:13px;margin-bottom:6px}#stat{font-family:monospace;color:#f4d69e} @media(max-width:840px){main{grid-template-columns:1fr}}
#keys{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;margin:8px 0}#keys button{padding:7px 0;background:#24685f}#keys button.closed{background:#943f32}aside label{margin:6px 0}aside p{font-size:13px;margin:6px 0}</style>
<small>HELLO 3DNEKO　 /　 GEOMETRY STUDY　 02</small><h1>关掉喷嘴，保留开口</h1>
<p>软行小腿局部　/　向右拖动旋转，向上拖动俯视。铜色为内壁背面，青色为外侧。点击编号切换喷嘴。</p>
<main><article><canvas id="view" width="880" height="730"></canvas><div id="stat"></div>
<section id="refs"></section></article>
<aside><b>16 个喷嘴　/　每格 22.5°</b><div id="keys"></div>
<select id="span"><option value="0">贯穿全长</option><option value="1">第 1 → 2 圈</option><option value="2" selected>第 2 → 3 圈</option><option value="3">第 3 → 4 圈</option><option value="4">第 4 → 5 圈</option></select> <button id="all">全部打开</button>
<p>红色已关。01 朝 +X，13 朝正面。开口时隐藏辅助线。铜色是同一层面的背面，没有加厚。</p><b>01　喷泉 · 圈间走势</b>
<label>横向切线倍率 <output></output><input type=range id="power" min=0 max=3 step=.1 value=1></label>
<label>施力范围　<select id="zone"><option>全部截面</option><option>仅第二圈右侧</option></select></label>
<label><input type=checkbox id="straight"> 显示直线桥接基线</label>
<label><input type=checkbox id="wire" checked> 显示内部采样网格</label>
<b>02　竹片 · 单边延伸</b>
<label>活动边延伸 / px <output></output><input type=range id="len" min=0 max=16 value=0></label>
<label>径向推移 / px <output></output><input type=range id="rise" min=-4 max=12 value=0></label>
<label>生长区方位 / ° <output></output><input type=range id="angle" min=-180 max=180 value=0></label>
<p>AB 扎根于第二圈。CD 携带第三圈局部移动，第四圈回到原位。变形幅度供演示，原画没有这块凸起。</p>
<button id="save">导出 OBJ</button> <button id="reset">只看母片</button> <button onclick="location.reload()">复位</button>
<p>原图手工取点，按图像像素计。正侧同高拟合椭圆，背面只核对宽度。两端刻意敞开。</p></aside></main>
<footer>背面宽度差（母片 − 手标）　<span id="res"></span> px　·　模型轴向向上，前方为 −Y。打开源码可改 samples、slopes 和 grow。</footer>
<script>
/*CORE*/
const $=id=>document.getElementById(id),c=$('view'),ctx=c.getContext('2d');
let yaw=-.18,tilt=.14,M,S,T,center;
const base=loft(samples,()=>1,true);
function proj([x,y,z]){
 const a=x*Math.cos(yaw)+y*Math.sin(yaw),d=y*Math.cos(yaw)-x*Math.sin(yaw);
 return [440+3.7*a,365-3.7*((z-85)*Math.cos(tilt)+d*Math.sin(tilt)),d*Math.cos(tilt)-(z-85)*Math.sin(tilt)];
}
function path(ps,col,w=1,fill){
 ctx.beginPath();for(const [x,y] of ps)ctx.lineTo(x,y);
 if(fill){ctx.closePath();ctx.fillStyle=fill;ctx.fill()}
 if(w){ctx.lineWidth=w;ctx.strokeStyle=col;ctx.stroke()}
}
function draw(){
 ctx.clearRect(0,0,880,730);
 const q=M.P.map(proj);
 const faces=M.F.map(f=>[f,f.reduce((s,i)=>s+q[i][2],0)]).sort((a,b)=>b[1]-a[1]);
 for(const [f] of faces){
  const [a,b,d]=f.map(i=>M.P[i]),n=unit(cross(sub(b,a),sub(d,a)));
  const l=33+32*Math.max(0,dot(n,[.35,-.7,.6]));
  const back=n[1]*Math.cos(yaw)-n[0]*Math.sin(yaw)>0;
  const col=back?'hsl(23 36% '+(l*.8)+'%)':'hsl(187 40% '+l+'%)';
  path(f.map(i=>q[i]),$('wire').checked?'#15283b':col,1.2,col);
 }
 if(off.size)return;
 function line(F,color,w=2){path(Array.from({length:97},(_,i)=>proj(F(i/96))),color,w)}
 if($('straight').checked){ctx.setLineDash([7,6]);for(let j=0;j<12;j++)path(samples.map(r=>proj(base(j*tau/12,r[0]))),'#d7dbe1a0',1.6);ctx.setLineDash([])}
 for(const [y] of samples)line(t=>S(t*tau,y),'#75e5d5b0');
 for(let j=0;j<8;j++)line(t=>S(j*tau/8,820+170*t),'#73e9d594',1.5);
 for(const h of [-.55,.55])line(t=>T(center+h,860+t*50),'#ffc569',3);
 for(const y of [860,910])line(t=>T(center-.55+t*1.1,y),y===860?'#92ffdd':'#ffbf52',5);
 ctx.font='bold 21px system-ui';
 for(const [k,h,y] of [['A',-.55,860],['B',.55,860],['C',.55,910],['D',-.55,910]]){
  const [x,v]=proj(T(center+h,y));ctx.fillStyle=y===860?'#a2ffdd':'#ffcf81';ctx.beginPath();ctx.arc(x,v,6,0,tau);ctx.fill();ctx.fillText(k,x+7,v-7);
 }
}
const off=new Set([13,14]);
for(let i=1;i<=16;i++){
 const b=document.createElement('button');b.textContent=String(i).padStart(2,'0');
 b.onclick=()=>{if(off.has(i))off.delete(i);else off.add(i);update()};
 $('keys').append(b);
}
$('all').onclick=()=>{off.clear();update()};
function update(){
 document.querySelectorAll('input[type=range]').forEach(el=>el.previousElementSibling.textContent=el.value);
 center=+$('angle').value*tau/360;
 const w=+$('power').value;
 S=loft(samples,(i,u)=>$('zone').selectedIndex===0?w:1+(w-1)*(i===1?Math.max(0,Math.cos(u))**2:0));
 T=grow(S,{center,length:+$('len').value,height:+$('rise').value});
 M=mesh(T,64,12,{off:[...off],span:+$('span').value});
 Array.from($('keys').children).forEach((b,i)=>b.classList.toggle('closed',off.has(i+1)));
 $('straight').disabled=off.size>0;
 $('save').disabled=!M.F.length;
 let delta=0;
 for(let y=820;y<=990;y++)for(let i=0;i<32;i++)delta=Math.max(delta,norm(sub(S(i*tau/32,y),base(i*tau/32,y))));
 $('stat').textContent='母片偏离直线桥接最大值 '+delta.toFixed(2)+' px　 /　活动边位移 '+norm(sub(T(center,910),S(center,910))).toFixed(2)+' px';
 $('stat').textContent=M.F.length+' 四边面　/　'+M.P.length+' 顶点　/　空出 '+off.size*22.5+'°';
 draw();
}
document.querySelectorAll('input,select').forEach(e=>e.oninput=update);
c.onpointerdown=e=>c.setPointerCapture(e.pointerId);
c.onpointermove=e=>{if(c.hasPointerCapture(e.pointerId)){yaw+=e.movementX*.012;tilt=Math.max(-1.4,Math.min(1.4,tilt-e.movementY*.01));draw()}};
$('reset').onclick=()=>{$('rise').value=$('len').value=0;update()};
$('save').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([obj(M)]));a.download='strip.obj';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)};
const pic='DATAURI';
[353,976,1710].forEach((x,i)=>{
 const dots=samples.map(r=>r.slice(1+2*i,3+2*i).map(a=>'<circle fill="#ed3755" stroke="white" stroke-width=".8" cx="'+a+'" cy="'+r[0]+'" r="2.5"/>').join('')).join('');
 $('refs').insertAdjacentHTML('beforeend','<figure><figcaption>'+['正面 X','侧面 Y','背面 · 留出核对'][i]+'</figcaption><svg viewBox="'+(x-57)+' 802 114 205"><image width="2048" height="1152" href="'+pic+'"/>'+dots+'</svg></figure>');
});
$('res').textContent=samples.map(([y,l,r,f,b,x,z])=>r-l-(z-x)).join(' / ');
update();
</script>
