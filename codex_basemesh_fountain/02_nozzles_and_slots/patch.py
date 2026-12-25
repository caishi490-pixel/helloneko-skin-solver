from pathlib import Path
def get(f):return Path(f).read_text(encoding='utf-8-sig')
def save(f,s):Path(f).write_text(s,encoding='utf8')
s=get('geometry.js')
s=s[:s.index('function mesh(')]+"""// Nozzle IDs 1..16, centered at 0, 22.5, ... degrees.
// span 0 = entire length. 1..4 = one interval between rings.
function mesh(S,N=64,K=12,{off=[],span=0}={}){
 if(!Number.isInteger(N)||N%32||N<32||!Number.isInteger(K)||K<1||
    !Number.isInteger(span)||span<0||span>=samples.length||
    off.some(id=>!Number.isInteger(id)||id<1||id>16))throw Error('Invalid nozzle layout');
 const P=[],F=[],ids=new Map(),closed=new Set(off);
 function vertex(j,i){
  i=i%N;
  const key=j*N+i;
  if(!ids.has(key)){
   const k=Math.min(samples.length-2,Math.floor(j/K));
   const y=samples[k][0]+(samples[k+1][0]-samples[k][0])*(j/K-k);
   ids.set(key,P.length);
   P.push(S(tau*i/N,y));
  }
  return ids.get(key);
 }
 for(let j=0;j<(samples.length-1)*K;j++){
  const active=span===0||span===1+Math.floor(j/K);
  for(let i=0;i<N;i++){
   const id=1+Math.floor((i+.5)*16/N+.5)%16;
   if(active&&closed.has(id))continue;
   F.push([vertex(j,i),vertex(j+1,i),vertex(j+1,i+1),vertex(j,i+1)]);
  }
 }
 return {P,F,N,K};
}
"""+s[s.index('function obj('):]
save('geometry.js',s)
s=get('viewer.tpl').replace('五圈截面 · 一条扎根的边','关掉喷嘴，保留开口').replace('STUDY　 01','STUDY　 02').replace('灰线是直线桥接，青线是母片，金线是活动边。','铜色为内壁背面，青色为外侧。点击编号切换喷嘴。').replace('id="straight" checked','id="straight"').replace('id="wire">','id="wire" checked>').replace('value=10>','value=0>').replace('value=8>','value=0>')
s=s.replace('</style>','''#keys{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;margin:8px 0}#keys button{padding:7px 0;background:#24685f}#keys button.closed{background:#943f32}aside label{margin:6px 0}aside p{font-size:13px;margin:6px 0}</style>''')
s=s.replace('<aside><b>', '''<aside><b>16 个喷嘴　/　每格 22.5°</b><div id="keys"></div>
<select id="span"><option value="0">贯穿全长</option><option value="1">第 1 → 2 圈</option><option value="2" selected>第 2 → 3 圈</option><option value="3">第 3 → 4 圈</option><option value="4">第 4 → 5 圈</option></select> <button id="all">全部打开</button>
<p>红色已关。01 朝 +X，13 朝正面。开口时隐藏辅助线。铜色是同一层面的背面，没有加厚。</p><b>''')
s=s.replace('let yaw=.32','let yaw=-.18').replace('const col=\'hsl(204 32% \'+l+\'%)\';',"""const back=n[1]*Math.cos(yaw)-n[0]*Math.sin(yaw)>0;
  const col=back?'hsl(23 36% '+(l*.8)+'%)':'hsl(187 40% '+l+'%)';""")
s=s.replace(' function line(F',' if(off.size)return;\n function line(F')
s=s.replace('function update(){',"""const off=new Set([13,14]);
for(let i=1;i<=16;i++){
 const b=document.createElement('button');b.textContent=String(i).padStart(2,'0');
 b.onclick=()=>{if(off.has(i))off.delete(i);else off.add(i);update()};
 $('keys').append(b);
}
$('all').onclick=()=>{off.clear();update()};
function update(){""").replace('M=mesh(T);',"""M=mesh(T,64,12,{off:[...off],span:+$('span').value});
 Array.from($('keys').children).forEach((b,i)=>b.classList.toggle('closed',off.has(i+1)));
 $('straight').disabled=off.size>0;
 $('save').disabled=!M.F.length;""")
s=s.replace(" draw();\n}", """ $('stat').textContent=M.F.length+' 四边面　/　'+M.P.length+' 顶点　/　空出 '+off.size*22.5+'°';
 draw();
}""")
s=s.replace("const l=33+32","const l=33+32").replace("n,[.35,-.7,.6]","n,[.35,-.7,.6]")
save('viewer.tpl',s)
save('build.js',get('build.js').replace('Fountain.html','Fountain02.html'))
save('check.py',get('check.py').replace('Fountain.html','Fountain02.html'))
save('test.js',get('test.js').replace('f[0]%M.N','M.F.indexOf(f)%M.N').replace('for(const f of M.F)','for(const [fi,f] of M.F.entries())').replace('M.F.indexOf(f)','fi'))
