const {mesh,loft,samples,obj}=require('./geometry'),assert=require('assert'),fs=require('fs');
for(const [name,off,span] of [['one',[13],2],['two',[13,14],2],['seam',[16,1],2],['slot',[13,14],0]]){
 const m=mesh(loft(samples),64,12,{off,span});
 assert.equal(m.F.length,3072-off.length*(span?48:192));
 assert.equal(new Set(m.F.flat()).size,m.P.length);
 fs.writeFileSync(name+'.obj',obj(m));
}
