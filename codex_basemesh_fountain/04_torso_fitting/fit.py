from PIL import Image
import numpy as np,json,csv
a=np.asarray(Image.open('Side.png').convert('RGB')).min(2)<228
pts=json.load(open('points.json',encoding='utf8'))
# align chest (250) and posterior hip (415) vertically; scale x from vertical.
k=165/270
def side(y):
 row=round(420+(y-250)/k)
 ix=np.where(a[row])[0]
 return [round(718+(i-470)*k,2) for i in [ix.min(),ix.max()]]
for y in [250,260,270,280,292,315,331,350,365,380,395,415,430,445]:
 print(y,side(y))
def curve(part):
 p=[(v['y'],v['x']) for v in pts if v['part']==part]
 return lambda y:float(np.interp(y,*zip(*p)))
L,R=curve('躯干·图左'),curve('躯干·图右')
# Explicit front view filter
pts=[p for p in pts if p['view']=='F']
L,R=curve('躯干·图左'),curve('躯干·图右')
pts=json.load(open('points.json',encoding='utf8'))
fore=curve('颈至胸前缘');belly=curve('腹腰至腿前缘');rear=curve('臀部可见段')
rows=[[163,18,778,816],[174,18.5,779,818],[180,24,780,820],[185,38,779,823],[188,60,777,825],[195,71,772,829],[205,76,761,831],[216,74,748,833],[227,68,736,834],[236,60,726,833],[241,57,722,832]]
with open('profile.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['y','radius','anterior','posterior','new_side_front','new_side_back','back_source'])
 for r in rows:w.writerow(r+['','','design'])
 for y in [245,250,255,260,265,270,275,280,286,292,303,315,323,331,340,350,354,365,380,395,405,415,430,440,445]:
  front=(fore if y<=280 else belly)(y)
  u,v=side(y)
  back=np.interp(y,[245,250,270],[831,829,823]) if y<=270 else rear(y) if y>=354 else v+np.interp(y,[270,354],[823-side(270)[1],823-side(354)[1]])
  w.writerow([y,round((R(y)-L(y))/2,3),round(front,3),round(back,3),u,v,'aligned' if 270<y<354 else 'original'])
