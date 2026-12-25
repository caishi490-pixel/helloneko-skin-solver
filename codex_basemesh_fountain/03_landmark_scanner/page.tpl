<!doctype html><meta charset=utf-8><title>软行 · 三视图取点</title>
<style>body{margin:0;background:#eef0f6;font:15px system-ui;color:#273550}header,footer{padding:12px 2vw}button,label{margin:4px;padding:7px;border:0;border-radius:6px;background:white;cursor:pointer}button:hover{background:#abdfe7}svg{width:100%;height:74vh;display:block;background:white;touch-action:none}circle{cursor:move}circle:hover{stroke:black}b{margin-right:18px}output{display:block;margin-top:9px;color:#336b74}</style>
<header><b>软行　/　体型参考 01</b><button onclick="zoom(0)">全身</button><button onclick="zoom(1)">肩腰髋</button><button onclick="zoom(2)">侧面</button><button onclick="zoom(3)">正面</button><button onclick="zoom(4)">背面</button><button onclick="download()">导出当前 JSON</button><button onclick="location.reload()">复位</button><br>
<label><input id="R" type=checkbox checked>红 · 可见外缘</label><label><input id="Y" type=checkbox checked>黄 · 内部分界</label><label><input id="B" type=checkbox checked>蓝 · 推定骨架</label><label><input id="join" type=checkbox checked>连线</label><label><input id="guide" type=checkbox>同高辅助线</label>
<output id="msg"></output></header>
<svg id="map" viewBox="0 0 1672 941"><image width="1672" height="941" href="data:image/png;base64,IMGDATA"/><g id="lines"></g><g id="pts"></g></svg>
<footer>原图 1672 × 941，左上角为原点。拖动点可校正，刷新前请导出。侧面后腰与部分臀线被手臂遮挡，保留断口。红黄点为生成图上的近似标注，蓝点为推测。<br>F 正面　S 侧面　B 背面　·　只标躯干和四肢的主要转折，未细分手指、脚趾、头部。</footer>
<script>
const data=POINTDATA,el=id=>document.getElementById(id),svg=el('map'),rgb={R:'#ed2446',Y:'#ffd023',B:'#1669ec'};
const make=(id,t,attr)=>{let n=document.createElementNS(svg.namespaceURI,t);for(let k in attr)n.setAttribute(k,attr[k]);el(id).append(n);return n};
let active=null;
function zoom(i){svg.setAttribute('viewBox',['0 0 1672 941','166 144 1350 346','665 138 254 345','160 140 330 350','1170 140 350 350'][i]);draw()}
function draw(){
 el('lines').replaceChildren();el('pts').replaceChildren();
 const r=Math.min(4.2,svg.viewBox.baseVal.height/150);
 if(el('guide').checked)for(let y of [190,250,315,415,449,610,830])make('lines','line',{x1:0,x2:1672,y1:y,y2:y,stroke:'#619594','stroke-width':1,'stroke-dasharray':'6 6'});
 data.forEach((p,i)=>{
 const k=p.layer;if(!el(k).checked)return;
 const q=data[i-1];
 if(p.index&&el('join').checked)make('lines','line',{x1:q.x,y1:q.y,x2:p.x,y2:p.y,stroke:rgb[k],'stroke-width':r*.42,'stroke-dasharray':k=='B'?'6 4':'none',opacity:.83});
 const n=make('pts','circle',{cx:p.x,cy:p.y,r:k=='B'?r*1.35:r,fill:rgb[k],stroke:k=='Y'?'#775000':'white','stroke-width':r*.32});
 n.onpointerenter=()=>show(p);n.onpointerdown=e=>{active=p;svg.setPointerCapture(e.pointerId);show(p)};
 });
}
function show(p){el('msg').textContent=p.id+'　'+p.part+'　X '+p.x+'　Y '+p.y+'　'+p.status}
svg.onpointermove=e=>{if(!active)return;let t=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());active.x=Math.max(0,Math.min(1671,Math.round(t.x)));active.y=Math.max(0,Math.min(940,Math.round(t.y)));show(active);draw()};
svg.onpointerup=svg.onpointercancel=svg.onlostpointercapture=()=>active=null;
function download(){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)]));a.download='adjusted.json';a.click()}
document.querySelectorAll('input').forEach(n=>n.onchange=draw);
el('msg').textContent=data.length+' 个标记　·　指向任一点查看坐标';draw();
</script>
