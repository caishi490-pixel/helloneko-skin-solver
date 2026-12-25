const {samples:R,tau,loft,ring,grow,normal,mesh,obj,sub,norm,cross,dot}=require('./geometry');
const fs=require('fs'),assert=require('assert');
let err=0,jump=0,seam=0,triangles=0,minArea=Infinity;
for(let weight of [0,1,2,3])for(let height of [-4,0,8,12]){
 for(const length of [0,8,16]){
 const S=loft(R,()=>weight),T=grow(S,{height,length});
 for(let i=0;i<96;i++){
  const u=i*tau/96;
  for(const row of R){
   let y=row[0],e=1e-4;
   err=Math.max(err,norm(sub(S(u,y),ring(row,u))));
   if(y>820&&y<990)jump=Math.max(jump,norm(sub(sub(T(u,y+e),T(u,y)),sub(T(u,y),T(u,y-e))))/e);
  }
  for(let y=820;y<=990;y+=2)seam=Math.max(seam,norm(sub(T(0,y),T(tau,y))));
 }
 for(const a of [-1.4,1.4])for(let y=860;y<=960;y++)assert(norm(sub(T(a,y),S(a,y)))<1e-9);
 for(const a of [-.55,0,.55]){
   assert(norm(sub(T(a,860),S(a,860)))<1e-9);
   assert(norm(sub(sub(T(a,910),S(a,910)),[height*Math.cos(a),height*Math.sin(a),-length]))<1e-9);
 }
 const M=mesh(T);
 for(const [fi,f] of M.F.entries())for(const idx of [[0,1,2],[0,2,3]]){
  const [a,b,c]=idx.map(i=>M.P[f[i]]),n=cross(sub(b,a),sub(c,a));
  const u=tau*(fi%M.N+.5)/M.N;
  assert(dot(n,[Math.cos(u),Math.sin(u),0])>0,JSON.stringify({weight,height,length,f}));
  minArea=Math.min(minArea,norm(n)/2);triangles++;
 }
}
}
assert(err<1e-9&&jump<1e-4&&seam<1e-9);
const S=loft(R);
for(const [name,T] of Object.entries({linear:loft(R,()=>1,true),mother:S,grown:grow(S,{height:8,length:10})})){
 fs.writeFileSync(name+'.obj',obj(mesh(T)));
 console.log(name,'x(885)',T(0,885)[0]);
}
console.log({err,jump,seam,triangles,minArea,backWidthResidual:R.map(([y,l,r,f,b,x,z])=>r-l-(z-x))});
