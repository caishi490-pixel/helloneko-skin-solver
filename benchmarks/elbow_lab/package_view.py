from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent
def make():
    data=json.loads((ROOT/'final_data.json').read_text(encoding='utf8'))
    c=json.loads((ROOT/'blender_check.json').read_text(encoding='utf8'))
    assert c['lock']==data['final']['id']
    data['check']={'version':c['blender'],'thickness':c['thickness'],'maxmm':max(r['error_mm'] for rec in c['frames'].values() for r in rec.values())}
    for name,candidate in data['candidates'].items():
        f=c['frames'][name]
        candidate['live']['hits']=[f[str(d)]['nonadjacent_pairs'] for d in range(151)]
        candidate['hitids']=[f[str(d)].get('hit_vertices',[]) for d in range(151)]
    data['gr']=[data['r'][data['x'].index(i)] if i in data['x'] else None for i in data['gx']]
    from lab import profile
    import numpy as np
    data['gr']=profile(np.asarray(data['gx'])).tolist()
    template=(ROOT/'viewer.html').read_text(encoding='utf8')
    js=(ROOT/'viewer.js').read_text(encoding='utf8')
    template=template.replace('</style>',(ROOT/'sandbox.css').read_text(encoding='utf8')+'</style>')
    template=template.replace('<details class="sheet more"',(ROOT/'sandbox.html').read_text(encoding='utf8')+'<details class="sheet more"')
    js+='\n;'+(ROOT/'sandbox.js').read_text(encoding='utf8')
    page=template.replace('__DATA__',json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)).replace('__JS__',js)
    (ROOT/'ElbowLab.html').write_text(page,encoding='utf8')
if __name__=='__main__':make()
