import os
"""Reproduce in a fresh subdirectory, never overwrite existing experiment data."""
import argparse,os,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
FILES=('lab.py solve.py evaluate.py refine.py lock_refined.py report.py contact.py finalize_data.py '
       'build_blend.py reopen.py package_view.py verify.py spec.json viewer.js viewer.html sandbox.js sandbox.html sandbox.css').split()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blender',default=shutil.which('blender') or os.environ.get('BLENDER_EXE', 'blender'))
    parser.add_argument('--locked',action='store_true',help='Reuse the three included candidate locks.')
    parser.add_argument('--cpu-only',action='store_true',help='Only produce CPU results without Blender collision checks or viewer.')
    args=parser.parse_args()
    exe=Path(args.blender).absolute()
    if not args.cpu_only and not exe.is_file():
        parser.error('Provide --blender PATH_TO_BLENDER or choose --cpu-only')
    work=Path(tempfile.mkdtemp(dir=ROOT,prefix='results-'))
    print('Result folder:',work,flush=True)
    for name in FILES+(['lock.json','refined.json','contact_lock.json'] if args.locked else []):
        shutil.copy2(ROOT/name,work/name)
    env=os.environ.copy();env['PYTHONUTF8']='1';env['OPENBLAS_NUM_THREADS']='1'
    def call(args):
        subprocess.run(args,cwd=work,env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if args[0]==str(exe) else 0)
    for code in ['solve','evaluate','lock_refined','report','contact','finalize_data']:
        if args.locked and code in ['solve','lock_refined','contact']:continue
        call([sys.executable,code+'.py'])
    if args.cpu_only:
        print('CPU stage complete. Collision checks still required.');return
    base=[str(exe),'--background','--factory-startup','--disable-autoexec','-t','4']
    call(base+['--python-exit-code','1','--python','build_blend.py'])
    call(base+['ElbowLab.blend','--python-exit-code','1','--python','reopen.py'])
    call([sys.executable,'verify.py'])
    call([sys.executable,'package_view.py'])
    print('Run complete:',work,flush=True)
if __name__=='__main__':main()
