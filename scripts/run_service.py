"""Run exactly one requested local service in foreground. No login or scheduling."""
from pathlib import Path
import os, sys, subprocess, argparse
ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT.parent/'touzi'/'CESH_Windows_Lab_v0.2'
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('service',choices=('core','health','lab','tb','yaobi'))
    name=parser.parse_args().service
    mainpy=ROOT/'.venv/Scripts/python.exe'
    ctlpy=ROOT/'control_center/.venv/Scripts/python.exe'
    d,py,args={
        'core':(ROOT,mainpy,['-m','cesh.feeds.service']),
        'health':(ROOT,ctlpy,['-m','cesh.health']),
        'lab':(LAB,sys.executable,['radar.py','--silent']),
        'tb':(ROOT,mainpy,['-m','top_bottom.serve','start']),
        'yaobi':(LAB.parent/'yaobi',sys.executable,[str(ROOT/'scripts/public_snapshots.py'),'live'])
    }[name]
    if name=='yaobi':
        import psutil
        for x in psutil.process_iter(['name']):
            if not (x.info['name'] or '').lower().startswith('python'):continue
            try:
                if Path(x.cwd())==d and any(Path(a).name in ('scanner.py','public_snapshots.py') for a in x.cmdline()[1:]):
                    sys.exit('A market collector is already present.')
            except psutil.Error:continue
    env=dict(os.environ,PYTHONUTF8='1',CESH_LIVE_ONLY='1',WHALE_PORT='8794')
    for key in ('CESH_DB','CESH_WCI_DB','PYTHONPATH'):env.pop(key,None)
    raise SystemExit(subprocess.call([py,'-B',*args],cwd=d,env=env))
if __name__=='__main__':main()

