from pathlib import Path
p=Path('model.py');s=p.read_text().replace('N=48','''import numpy as np
Y=np.array([r[0] for r in rows])
raw=np.array(rows)
grid=np.arange(Y[0],Y[-1]+1)
for col,rad in [(1,5.5),(2,4.0),(3,5.5)]:
 v=np.interp(grid,Y,raw[:,col])
 for r in rows:
  w=np.exp(-.5*((grid-r[0])/rad)**2)
  r[col]=float(w@v/w.sum())
N=64''').replace('18*G(x,.47,.34)-5*G(x,0,.18)','10*G(x,.46,.43)-1.5*G(x,0,.26)').replace('G(y,252,25)','G(y,250,29)').replace('9*G(x,.37,.33)-3*G(x,0,.15)','7*G(x,.37,.39)-1.8*G(x,0,.22)').replace('G(y,419,34)','G(y,419,40)')
s=s.replace('z=305-y','''# mild shoulder cap and clavicular contour
   depth+=.045*G(y,204,22)*G(abs(u),.76,.19)*v
   z=305-y''')
p.write_text(s)
p=Path('verify.py');s=p.read_text().replace('0,40,90,180','0,-40,-90,180')
s=s.replace('for j,ang', '''import numpy as np,csv
rows=list(csv.reader(open(p/'profile.csv')))[1:]
out=[]
for row in rows[1:-1]:
 y,r,a,d=map(float,row[:4]);z=(305-y)*.002
 cuts=[]
 for e in m.edges:
  l,h=[m.vertices[i].co for i in e.vertices]
  if min(l.z,h.z)<=z<max(l.z,h.z):cuts.append(l.lerp(h,(z-l.z)/(h.z-l.z)))
 if cuts:
  out.append([y,max(t.x for t in cuts)*500-r,min(t.y for t in cuts)*500+785-a,max(t.y for t in cuts)*500+785-d])
with open(p/'errors.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['y','half_width_error','front_error','back_error']);w.writerows(out)
print('MAE',np.mean(abs(np.array(out)[:,1:]),axis=0))
for j,ang''')
p.write_text(s)
