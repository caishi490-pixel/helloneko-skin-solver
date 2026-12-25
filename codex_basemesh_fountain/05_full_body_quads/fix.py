from pathlib import Path
p=Path('body.py')
s=p.read_text().replace('434,40,41','434,41.6,39.4').replace('451,41,40','451,41.8,39.3').replace('415+34','415+30').replace('max(0,449-z)','max(0,450-z)').replace('78,798,217,22,24','81,798,218,22,24').replace('87,798,232','89,798,234')
s=s.replace(' return [(x*.002',''' # Relax only the shoulder junction, keeping the section landmarks elsewhere.
 adj=[set() for _ in P]
 for face in F:
  for k,i in enumerate(face):
   adj[i].add(face[k-1]);adj[face[k-1]].add(i)
 Q=np.array(P)
 active=[i for i,(x,y,z) in enumerate(P) if 36<abs(x)<107 and 180<z<268 and adj[i]]
 for _ in range(10):
  Q[active]=[.52*Q[i]+.48*Q[list(adj[i])].mean(axis=0) for i in active]
 P[:]=Q.tolist()
 return [(x*.002''')
s=s[:s.index('   lo=')]+s[s.index('   def palm'):]
p.write_text(s)
