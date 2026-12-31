"""Public OKX supplement. Preserve upstream rows and actual receipt time."""
from pathlib import Path
from urllib.parse import urlencode
import zlib,shutil
import time,threading,json,ssl,sqlite3,contextlib,concurrent.futures,os,msvcrt,math
from cesh.feeds.network import PublicHTTPS
ROOT=Path(__file__).resolve().parents[2]
DIR=ROOT/'control_center/state/alpha'
DB=DIR/'research.sqlite'
YA=ROOT.parent/'touzi/yaobi/market.db'
TB=ROOT/'top_bottom/state/tb.sqlite3'
STEP=900000
def now():return time.time_ns()//1000000
def connect(path=DB,ro=False):
 c=sqlite3.connect(path.resolve().as_uri()+('?mode=ro' if ro else ''),uri=True,timeout=10)
 c.row_factory=sqlite3.Row
 if ro:c.execute('pragma query_only=on')
 return c
@contextlib.contextmanager
def lock(name):
 DIR.mkdir(exist_ok=True,parents=True)
 with (DIR/(name+'.lock')).open('a+b') as f:
  try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise SystemExit('already running: '+name)
  yield
def init():
 DIR.mkdir(exist_ok=True,parents=True)
 with contextlib.closing(connect()) as c:
  c.executescript("""pragma journal_mode=WAL;
  create table if not exists source(kind,symbol,cut integer,received integer,payload,primary key(kind,symbol,cut));
  create table if not exists failures(at,cut,symbol,kind,error);
  create table if not exists runs(cut integer primary key,planned,started,ended,total,status,config,error);
  create table if not exists result(cut,symbol,strategy,version,stage,reason,quality,candidate,computed,created,price,evidence,primary key(cut,symbol,strategy));
  create table if not exists switches(id primary key,onoff,changed);
  create table if not exists versions(id,version,created,params,primary key(id,version));
  create table if not exists lifecycle(id,at,status,reason,symbol,strategy,primary key(id,at,status));
  create table if not exists outcomes(id,horizon,at,outcome,primary key(id,horizon));
  create table if not exists cases(symbol,kind,asof,details,primary key(symbol,kind,asof));""")
gate=threading.Lock()
next_time=0
class Restricted(Exception):pass
def public(path,**params):
 global next_time
 for i in range(3):
  with gate:
   time.sleep(max(0,next_time-time.monotonic()))
   next_time=time.monotonic()+.23
  h=PublicHTTPS('www.okx.com',timeout=8,context=ssl.create_default_context())
  try:
   h.request('GET','/api/v5/'+path+'?'+urlencode(params),headers={'User-Agent':'CESH-Research/1.0'})
   r=h.getresponse()
   if r.status in (403,451):raise Restricted('HTTP '+str(r.status))
   if r.status==429:
    with gate:next_time=max(next_time,time.monotonic()+min(600,max(30,int(r.getheader('Retry-After','30')))))
    raise RuntimeError('HTTP 429')
   if r.status!=200:raise RuntimeError('HTTP '+str(r.status))
   d=json.load(r)
   if d.get('code')!='0' or not d.get('data'):raise RuntimeError('empty / code '+str(d.get('code')))
   return d['data']
  except Restricted:raise
  except Exception:
   if i==2:raise
   time.sleep(2**i)
  finally:h.close()
def payload(raw):
 if isinstance(raw,bytes):raw=zlib.decompress(raw)
 return json.loads(raw)
def pack(kind,data):
 raw=json.dumps(data,separators=(',',':'))
 return zlib.compress(raw.encode(),1) if kind in ('1m','15m','1Dutc') else raw
def source(kind,symbol,cut,fn):
 with contextlib.closing(connect()) as c:
  hit=c.execute('select received,payload from source where kind=? and symbol=? and cut=?',(kind,symbol,cut)).fetchone()
  if hit:return hit[0],payload(hit[1])
  try:
   data=fn()
   with c:c.execute('insert or ignore into source values(?,?,?,?,?)',(kind,symbol,cut,now(),pack(kind,data)))
   r=c.execute('select received,payload from source where kind=? and symbol=? and cut=?',(kind,symbol,cut)).fetchone()
   return r[0],payload(r[1])
  except Exception as e:
   with c:c.execute('insert into failures values(?,?,?,?,?)',(now(),cut,symbol,kind,type(e).__name__+' '+str(e)[:90]))
   raise
def instruments(cut,category='1'):
 r,data=source('universe','*',cut,lambda:public('public/instruments',instType='SWAP'))
 return {d['instId']:int(d['listTime']) for d in data if d['settleCcy']=='USDT' and d['state']=='live' and int(d['listTime'])<cut and (category is None or d.get('instCategory')==category)}
def interest(cut):
 t,data=source('oi','*',cut,lambda:public('public/open-interest',instType='SWAP'))
 return {d['instId']:[int(d['ts']),float(d['oiCcy'])] for d in data if d.get('oiCcy')}
def candles(sym,bar,cut,limit):
 return source(bar,sym,cut,lambda:public('market/candles',instId=sym,bar=bar,limit=limit))
def warm():
 init()
 cut=now()//STEP*STEP
 sym=instruments(cut)
 print('universe',len(sym),'OI',len(interest(cut)),flush=True)
 def daily(s):
  try:return bool(candles(s,'1Dutc',cut//86400000*86400000,92))
  except Exception:return False
 with concurrent.futures.ThreadPoolExecutor(6) as pool:print('daily',sum(pool.map(daily,sym)),flush=True)
if __name__=='__main__':
 with lock('warm'):warm()
