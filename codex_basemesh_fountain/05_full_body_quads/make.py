from pathlib import Path
s=Path('model.py').read_text()
s=s[:s.index('F=[]')]+Path('body.txt').read_text()+s[s.index('s=o.modifiers.new'):]
Path('body.py').write_text(s.replace('Torso.blend','Body.blend').replace('distance=1.05','distance=3.2;sp.region_3d.view_location=(0,0,-.32)'))
