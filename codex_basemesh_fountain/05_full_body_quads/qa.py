from pathlib import Path
p=Path('check.py')
s=p.read_text().replace('levels=1','levels=2').replace('for m in [o.data,o.evaluated_get(b.context.evaluated_depsgraph_get()).data]:','''for level,x,y in [(0,1,1),(1,1,1),(2,0,0),(2,1,0),(2,0,1),(2,1,1)]:
 o.data.shape_keys.key_blocks[1].value=x
 o.data.shape_keys.key_blocks[2].value=y
 o.modifiers[0].levels=level
 m=o.evaluated_get(b.context.evaluated_depsgraph_get()).data
 print('LEVEL',level,x,y)''').replace(' bm.free()',''' assert not hits and all(e.is_manifold for e in bm.edges)
 bm.free()''')
s+="""
for ob in sc.objects:
 if ob.type=='MESH':
  ob.modifiers.clear()
  w=ob.modifiers.new('Edges','WIREFRAME');w.thickness=.00084;w.use_replace=True
sc.render.filepath=str(p/'BodyWire.png');b.ops.render.render(write_still=True)
"""
p.write_text(s)
