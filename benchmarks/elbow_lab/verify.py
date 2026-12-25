"""Numerical regression checks. No network, scene edits or external data required."""
from finalize_data import *
import csv
def verify():
    a,b,c,W=get()
    z=json.loads((ROOT/'final_data.json').read_text(encoding='utf8'))
    checks=json.loads((ROOT/'blender_check.json').read_text(encoding='utf8'))
    assert checks['lock']==z['final']['id']==digest(ROOT/'contact_lock.json')[:12]
    expected=json.loads((ROOT/'reopen.json').read_text(encoding='utf8'))
    assert expected['objects']==6 and expected['max_weight_error']<1e-6
    x,phi=grid('mesh')
    surface=cloud(x,phi)
    wfinal=sample(W,x,phi)[0]
    assert np.allclose(wfinal[...,1:],z['candidates']['contact']['mesh'],atol=1e-8)
    assert len(G.reshape(-1,3))==533 and surface.size==16920
    for name,candidate in z['candidates'].items():
        w=np.array(candidate['graph'])[None]
        assert w.shape==(1,41,13,3) and w.min()>=-1e-8 and np.max(np.abs(w.sum(axis=3)-1))<1e-7
        dense=sample(w,x,phi)
        assert np.max(np.abs(dense[0,...,1:]-candidate['mesh']))<1e-7
        rest=transform(surface,dense,np.zeros((1,2)),0)
        assert np.max(np.abs(rest[0]-surface))<1e-8
        assert len(checks['frames'][name])==151
        assert max(s['error_mm'] for s in checks['frames'][name].values())<.002
    # A rigid arm games local geometry. Even a wrist hit does not imply a good skin.
    rec=lambda key:z['candidates'][key]['live']
    assert np.isclose(rec('rigid')['wrist'][120],260*np.sqrt(3))
    assert rec('rigid')['geom'][120]==0 and rec('rigid')['area'][120]==0
    assert rec('hard')['wrist'][120]<1e-6 and rec('hard')['flip'][120]>0
    assert np.isclose(rec('base')['area'][120],.50,atol=.001)
    assert rec('solve')['corner'][120]>100 and rec('contact')['corner'][120]<20
    assert rec('contact')['area'][120]<.10 and max(rec('contact')['wrist'])<1e-6
    assert max(rec('contact')['anchor'])<=4 and all(rec('contact')['ok'])
    # Independent sweeps explicitly keep the edge cases that fail.
    hits=lambda k,d:checks['frames'][k][str(d)]['nonadjacent_pairs']
    assert all(hits('contact',d)==0 for d in range(150))
    assert hits('contact',150)>0 and hits('smooth',144)>0
    assert checks['thickness']['1.15']['147']>0 and sum(checks['thickness']['0.85'].values())==0
    assert all(all(t['ok']) for t in z['final']['audit'].values())
    with (ROOT/'sweep.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.writer(f);names=['wrist','anchor','tilt','area','stretch','volume','flip','corner']
        writer.writerow(['model','angle_deg','wrist_mm','anchor_mm','tilt_deg','area_rel','edge_rms','volume_rel','flip_ratio','corner_deg','face_pairs','pass_all','cpu_blender_max_mm'])
        for name in ('rigid','base','contact','hard','solve','smooth'):
            r=rec(name)
            for d in range(151):
                writer.writerow([name,d]+[r[k][d] for k in names]+[hits(name,d),int(r['ok'][d] and hits(name,d)==0),checks['frames'][name][str(d)]['error_mm']])
    with (ROOT/'ElbowLab-C.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f);w.writerow(['vertex','x_mm','y_mm','z_mm','Upper','Forearm','Guide'])
        for i,(v,r) in enumerate(zip(surface.reshape(-1,3),wfinal.reshape(-1,3))):w.writerow([i]+list(v)+list(r))
    print('PASS | 6 skins, 533 proxy points, 5640 vertices each, 906 Blender poses, 42 thickness/angle cases, controls + failure regressions')
if __name__=='__main__':verify()
