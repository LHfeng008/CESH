"""Local Windows operator. No HTTP command surface. Never takes ownership of collectors."""
import argparse,csv,json,msvcrt,os,socket,subprocess,sys,time,urllib.request
from pathlib import Path

CC=Path(__file__).resolve().parent
ROOT=CC.parent
S=CC/'state'/'phase2b'
SERVICES={'pro':(8000,ROOT/'hedge_fund_pro'), 'cc':(8765,CC)}
def identity():
    sid=next(csv.reader(subprocess.check_output(['whoami.exe','/user','/fo','csv','/nh']).decode('mbcs','replace').splitlines()))[-1]
    if not (S/'operator.sid').exists() or sid!=(S/'operator.sid').read_text().strip():raise SystemExit('Windows identity mismatch')
def probe(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:%d/api/health'%port,timeout=2) as r:
            data=json.load(r)
            return data.get('mode')=='PAPER_ONLY' if port==8000 else data.get('port')==8765
    except Exception:return False
def log(name,event):
    with (S/'operator.jsonl').open('a',encoding='utf8') as h:h.write(json.dumps(dict(at=int(time.time()*1000),module=name,event=event))+'\n')
def exit_record(name,child,started,retries):
    at=int(time.time()*1000)
    report=dict(at=at,module=name,event="process exit",pid=child.pid,start=started,exit_code=child.returncode,
                last_heartbeat=None,last_success=None,last_error=None if not child.returncode else "abnormal exit",retries=retries)
    try:
        path=max(S.glob("soak-*.jsonl"),key=lambda p:p.stat().st_mtime)
        for line in reversed(path.read_text().splitlines()):
            row=json.loads(line)
            if row["at"]<started:break
            if name in row.get("pids",{}):
                if not report["last_heartbeat"]:report["last_heartbeat"]=row["at"]
                if name=="core" and row.get("ok"):
                    report["last_success"]=row["at"]
                    break
    except (ValueError,KeyError,OSError):pass
    with (S/"operator.jsonl").open("a",encoding="utf8") as f:f.write(json.dumps(report)+"\n")

def run(name):
    port,d=SERVICES[name]
    sys.path.insert(0,str(d))
    import uvicorn,threading
    server=uvicorn.Server(uvicorn.Config('app:app',host='127.0.0.1',port=port,access_log=False,log_level='warning'))
    def watch():
        while not (S/(name+'.stop')).exists():time.sleep(.5)
        server.should_exit=True
    threading.Thread(target=watch,daemon=True).start()
    server.run()
def delay(n):return min(60,2**n)
def supervise(name):
    port,d=SERVICES[name]
    with (S/(name+'.lock')).open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        stop=S/(name+'.stop')
        if stop.exists():stop.unlink()
        (S/(name+'.pid')).write_text(str(os.getpid()))
        exe=d/'.venv/Scripts/python.exe'
        if not exe.exists() or not (d/'dist/index.html').exists():log(name,'dependency missing');return
        for n in range(4):
            if stop.exists():return
            with socket.socket() as test:
                if test.connect_ex(('127.0.0.1',port))==0:log(name,'external listener: skipped');return
            log(name,'restart' if n else 'start')
            with (S/(name+'.err')).open('ab') as h:
                started=int(time.time()*1000)
                child=subprocess.Popen([exe,'-B',__file__,'serve',name,'app:app'],cwd=d,creationflags=subprocess.CREATE_NO_WINDOW,stderr=h,stdout=h)
                misses=0
                while child.poll() is None:
                    time.sleep(3 if misses==0 else 5)
                    if stop.exists():continue
                    misses=0 if probe(port) else misses+1
                    if misses==3:log(name,'health failed: inspect, no forced stop')
                    if not misses:time.sleep(3)
            exit_record(name,child,started,n)
            if stop.exists():log(name,'stopped');return
            log(name,'exit '+str(child.returncode))
            if n<3:time.sleep(delay(n+1))
        log(name,'paused after repeated failure')
def owned(name):
    import psutil
    try:
        x=psutil.Process(int((S/(name+'.pid')).read_text()))
        return x.username()==psutil.Process().username() and x.cmdline()[-2:]==['watch',name] and str(Path(__file__).resolve()) in x.cmdline()
    except Exception:return False
def main():
    identity()
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['start','stop','restart','watch','serve'])
    parser.add_argument('unit',choices=['all',*SERVICES])
    parser.add_argument('entry',nargs='?',choices=['app:app'])
    a=parser.parse_args()
    if a.action=='serve':return run(a.unit)
    if a.action=='watch':return supervise(a.unit)
    units=list(SERVICES) if a.unit=='all' else [a.unit]
    if a.action in ['stop','restart']:
        for name in reversed(units):
            if owned(name):
                (S/(name+'.stop')).touch()
                for _ in range(50):
                    if not owned(name):break
                    time.sleep(.4)
                if owned(name):raise SystemExit('Graceful exit pending')
    if a.action!='stop':
        for name in units:
            port,d=SERVICES[name]
            if not owned(name) and not probe(port):
                subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'watch',name],cwd=CC,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            for _ in range(20):
                if probe(port):break
                time.sleep(.5)
            print(name,'ready' if probe(port) else 'unavailable')
if __name__=='__main__':main()

