"""Public-only snapshots. Never run scanner.run_once, notifications or account methods."""
from pathlib import Path
import sqlite3,time,json,sys,contextlib,math,os,msvcrt
ROOT=Path(__file__).resolve().parents[1]
SIDE=ROOT.parent/"touzi"/"yaobi"
DB=SIDE/"market.db"
def sample(dest,limit):
    sys.path.insert(0,str(SIDE))
    import scanner
    if Path(scanner.__file__).resolve()!=SIDE/'scanner.py':raise RuntimeError("scanner path")
    hour=int(time.time())//3600*3600
    n=0
    with contextlib.closing(sqlite3.connect(dest.as_uri()+'?mode=rw',uri=True,timeout=10)) as c:
        for name,scan in [('okx',scanner.okx_scan),('binance',scanner.binance_scan)]:
            count=0
            try:
                for sym,bars,oi,rate in scan(hour):
                    if not bars or bars[-1][0]!=hour-3600:continue
                    _,_,_,price,vol=bars[-1]
                    if not (price>0 and vol>=0 and all(math.isfinite(x) for x in (price,vol,oi,rate) if x is not None)):continue
                    with c:
                        n+=c.execute("INSERT INTO snap VALUES(?,?,?,?,?,?,?) ON CONFLICT(ts,ex,symbol) DO NOTHING",
                            (hour,name,sym,price,vol,oi,rate)).rowcount
                    count+=1
                    if limit and count>=limit:break
            except Exception as e:print(name,type(e).__name__,flush=True)
            print(name,count,flush=True)
    return n
if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=='probe':
        f=Path(sys.argv[2]).resolve()
        if f==DB.resolve() or not f.name.endswith('.db'):sys.exit(2)
        first=sample(f,2);second=sample(f,2)
        print('trial',first,second)
        if not first or second:sys.exit(3)
    elif sys.argv[1:]==['live']:
        with (SIDE/'snapshot.lock').open('a+b') as lock:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            stop=SIDE/f'stop-{os.getpid()}.local'
            while not stop.exists():
                sample(DB,0)
                target=(int(time.time())//3600+1)*3600+120
                while time.time()<target and not stop.exists():time.sleep(3)
    else:sys.exit('live or probe TEST.db')

