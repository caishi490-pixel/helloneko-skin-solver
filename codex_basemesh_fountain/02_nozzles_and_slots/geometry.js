// geometry.js | units: image pixels. Axes: X right, Y posterior, Z up.
'use strict';
const tau=2*Math.PI;
// y, front left/right, lateral anterior/posterior, back left/right (mirrored limb)
// Manual silhouette estimates. Back view is held out, never fitted.
const samples=[
 [820,330,381,945,1006,1680,1736],
 [860,325,380,947,1008,1680,1740],
 [910,330,374,951,1003,1686,1735],
 [960,336,370,955,996,1691,1729],
 [990,338,369,956,992,1692,1726]
];
const add=(a,b)=>a.map((v,i)=>v+b[i]), sub=(a,b)=>a.map((v,i)=>v-b[i]);
const mul=(a,k)=>a.map(v=>v*k),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
const cross=([a,b,c],[x,y,z])=>[b*z-c*y,c*x-a*z,a*y-b*x];
const norm=a=>Math.hypot(...a),unit=a=>mul(a,1/Math.max(1e-12,norm(a)));
const mix=(a,b,t)=>add(mul(a,1-t),mul(b,t));
// The ellipse is a replaceable prior, not a recovered cross section.
function ring([y,l,r,f,b],u){
 return [(l+r)/2-353+(r-l)/2*Math.cos(u),
         (f+b)/2-976+(b-f)/2*Math.sin(u),990-y];
}
// Nonuniform 3-point derivatives, one-sided at ends.
// Only transverse slopes are scaled: z remains an exact projection coordinate.
function slopes(rows,u,weight){
 const p=rows.map(r=>ring(r,u)),h=p.slice(1).map((v,i)=>v[2]-p[i][2]);
 const sec=h.map((d,i)=>mul(sub(p[i+1],p[i]),1/d));
 return p.map((v,i)=>{
  const w=weight(i,u);
  const d=i===0?sec[0]:i===p.length-1?sec[i-1]:mix(sec[i-1],sec[i],h[i-1]/(h[i-1]+h[i]));
  return [w*d[0],w*d[1],1];
 });
}
function hermite(a,b,m,n,t,h){
 const s=1-t;
 return add(mix(a,b,t*t*(3-2*t)),mul(sub(mul(m,s),mul(n,t)),h*t*s));
}
function loft(rows,weight=()=>1,linear=false){
 if(rows.length<2||rows.some(([y,l,r,f,b],i)=>!(l<r&&f<b)||i&&y<=rows[i-1][0]))throw Error('Invalid sections');
 return (u,y)=>{
  let i=0;
  while(i<rows.length-2&&y>rows[i+1][0])i++;
  const a=ring(rows[i],u),b=ring(rows[i+1],u);
  const h=b[2]-a[2],t=(rows[i][0]-y)/h;
  if(linear)return mix(a,b,t);
  const d=slopes(rows,u,weight);
  return hermite(a,b,d[i],d[i+1],t,h);
 };
}
function normal(S,u,y){
 const e=0.0001;
 return mul(unit(cross(sub(S(u,y-e),S(u,y+e)),sub(S(u+e,y),S(u-e,y)))),-1);
}
// A,B at root; D,C at tip. Cubic Hermite blend transports neighbors.
// The falloff is outside the moving edge, so both tip corners move fully.
function smooth(x){x=Math.max(0,Math.min(1,x));return x*x*(3-2*x)}
function grow(S,{center=0,half=.55,margin=.85,root=860,tip=910,end=960,height=0,length=0}={}){
 if(!(root<tip&&tip<end&&half>0&&margin>0&&half+margin<Math.PI))throw Error('Invalid patch');
 if(Math.abs(length)*1.5>=Math.min(tip-root,end-tip))throw Error('Axial fold risk');
 return (u,y)=>{
  const x=Math.abs(Math.atan2(Math.sin(u-center),Math.cos(u-center)));
  const w=smooth((half+margin-x)/margin)*
    (y<=tip?smooth((y-root)/(tip-root)):smooth((end-y)/(end-tip)));
  return add(S(u,y),mul([height*Math.cos(u),height*Math.sin(u),-length],w));
 };
}
// Nozzle IDs 1..16, centered at 0, 22.5, ... degrees.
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
function obj({P,F}){return ['# open strip, units px',...P.map(p=>'v '+p.join(' ')),...F.map(f=>'f '+f.map(i=>i+1).join(' '))].join('\n')}
if(typeof module!=='undefined')module.exports={samples,tau,loft,ring,grow,normal,mesh,obj,sub,norm,cross,dot};


