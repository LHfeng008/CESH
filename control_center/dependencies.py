"""Fixed local targets. Adopt nothing. Only handle a child started by this guard."""
from operator_local import identity,S,CC,ROOT,log,delay,exit_record
from pathlib import Path
import os,sys,subprocess,msvcrt,time,socket,psutil,urllib.request,json
LAB=ROOT.parent/'touzi'/'CESH_Windows_Lab_v0.2'
YA=LAB.parent/'yaobi'
PY=ROOT/'.venv/Scripts/python.exe'
UNITS={
'health':(ROOT,sys.executable,['-m','cesh.health'],8766,'/registry'),
'core':(ROOT,PY,['-m','cesh.feeds.service'],None,None),
'tb':(ROOT,PY,['-m','top_bottom.serve','start'],8057,'/api/tb/health'),
'lab':(LAB,sys.executable,['radar.py','--silent'],8794,'/api/health'),
'yaobi':(YA,sys.executable,[str(ROOT/'scripts/public_snapshots.py'),'live'],None,None)}
def existing(key):
    d,_,args,port,_=UNITS[key]
    names={'core':['cesh.feeds.service'],'health':['cesh.health'],'tb':['top_bottom.serve','top_bottom.app:app'],'lab':['radar.py'],'yaobi':['scanner.py','public_snapshots.py']}[key]
    for x in psutil.process_iter(['name']):
        try:
            if (x.info['name'] or '').lower().startswith('python') and Path(x.cwd()) in (d,ROOT) and any(Path(a).name in names for a in x.cmdline()[1:]):return True
        except psutil.Error:continue
    if port:
        with socket.socket() as s:
            s.settimeout(.5)
            if s.connect_ex(('127.0.0.1',port))==0:return True
    return False
def guard(name):
    d,exe,args,port,path=UNITS[name]
    with (S/('guard-'+name+'.lock')).open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        env=dict(os.environ,PYTHONUTF8='1',WHALE_PORT='8794',CESH_LIVE_ONLY='1')
        for k in ['CESH_DB','CESH_WCI_DB','PYTHONPATH']:env.pop(k,None)
        if not Path(exe).is_file() or not d.is_dir():log(name,'preflight failed');return
        for i in range(4):
            if existing(name):log(name,'external owner; not adopted');return
            log(name,'start' if i==0 else 'restart')
            started=int(time.time()*1000)
            child=subprocess.Popen([exe,'-B',*args],cwd=d,env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            ret=child.wait()
            exit_record(name,child,started,i)
            if ret==0:log(name,'normal stop');return
            log(name,'exit '+str(ret))
            if i<3:time.sleep(delay(i+1))
        log(name,'paused after repeated failure')
def start():
    for name,(d,exe,args,port,path) in UNITS.items():
        if existing(name):continue
        subprocess.Popen([sys.executable,'-B',__file__,name],cwd=CC,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(12):
            time.sleep(1)
            try:
                if port:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:'+str(port)+path,timeout=3) as res:json.load(res)
                elif not existing(name):continue
                break
            except Exception:continue
        else:log(name,'dependency unavailable')
if __name__=='__main__':
    identity()
    if sys.argv[1:]==['start']:start()
    elif len(sys.argv)==2 and sys.argv[1] in UNITS:guard(sys.argv[1])
    else:sys.exit('start or fixed target required')

