const fs=require('fs'),read=p=>fs.readFileSync(p,'utf8');
fs.writeFileSync('Fountain02.html',read('viewer.tpl').replace('/*CORE*/',()=>read('geometry.js')).replace('DATAURI','data:image/png;base64,'+fs.readFileSync(process.argv[2]).toString('base64')));
