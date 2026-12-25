const fs=require('fs');
let s=fs.readFileSync('geometry.js','utf8');
s=s.slice(0,s.indexOf('// Rectangular'))+`// A,B at root; D,C at tip. Cubic Hermite blend transports neighbors.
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
`+s.slice(s.indexOf('function mesh'));
fs.writeFileSync('geometry.js',s);
s=fs.readFileSync('test.js','utf8').replace('const S=loft(R,()=>weight),T=grow(S,{height});','for(const length of [0,8,16]){\n const S=loft(R,()=>weight),T=grow(S,{height,length});').replace('sub(T(u,y),ring','sub(S(u,y),ring');
s=s.slice(0,s.indexOf(' for(const a of'))+` for(const a of [-1.4,1.4])for(let y=860;y<=960;y++)assert(norm(sub(T(a,y),S(a,y)))<1e-9);
 for(const a of [-.55,0,.55]){
   assert(norm(sub(T(a,860),S(a,860)))<1e-9);
   assert(norm(sub(sub(T(a,910),S(a,910)),[height*Math.cos(a),height*Math.sin(a),-length]))<1e-9);
 }
`+s.slice(s.indexOf(' const M='));
s=s.replace('assert(err','}\nassert(err').replace('height:8','height:8,length:10').replace('assert(dot(n,[Math.cos(u),Math.sin(u),0])>0);','assert(dot(n,[Math.cos(u),Math.sin(u),0])>0,JSON.stringify({weight,height,length,f}));');
fs.writeFileSync('test.js',s);
