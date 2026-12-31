"""Bounded OKX spot minute repair. Quarantine only, never writes production."""
import argparse,sqlite3,time,datetime,contextlib,msvcrt,json,sys,math
from quality import ROOT,db,ms,ZONE,date
from operator_local import identity
sys.path.insert(0,str(ROOT))
from cesh.feeds.network import PublicHTTPS
DIR=ROOT/'control_center/state/phase2c'
TB=ROOT/'top_bottom/state/tb.sqlite3'
def gaps(symbol):
 with db(TB) as c:
  return [(x,y-60000) for x,y in c.execute("""with g as (select end,lead(time) over(order by time) t from bars where exchange='okx' and market='spot' and interval='1m' and symbol=? and confirmed=1) select end,t from g where end<t order by end desc""",(symbol,))]
def plan(c,s,day):
 windows=gaps(s)
 if day:
  t=int(datetime.datetime.fromisoformat(day).replace(tzinfo=ZONE).timestamp()*1000)
  windows=[(max(x,t),min(y,t+86340000)) for x,y in windows if x<t+86400000 and y>=t]
 if not windows:return
 x,y=windows[0];x=max(x,y-240000)
 c.execute("insert or ignore into jobs values(?,?,?,'queued',0,0,0,null)",(s,x,y))
def run(c,cap):
 for _ in range(min(4,cap)):
  if (DIR/'pause').exists():break
  r=c.execute("select * from jobs where state in ('queued','running','retry') and tries<3 and next<=? order by tries,start limit 1",(ms(),)).fetchone()
  if not r:break
  s,x,y,_,n,*_=r
  c.execute("update jobs set state='running',tries=tries+1 where symbol=? and start=?",(s,x));c.commit()
  try:
   time.sleep(1)
   h=PublicHTTPS('www.okx.com',timeout=9)
   h.request('GET',f'/api/v5/market/history-candles?instId={s[:3]}-USDT&bar=1m&after={y+60000}&limit={(y-x)//60000+1}')
   resp=h.getresponse()
   if resp.status!=200:raise ValueError('HTTP '+str(resp.status))
   raw=json.load(resp)['data'];h.close()
   batch={}
   for a in raw:
    t=int(a[0]);o,hi,lo,p,v=map(float,a[1:6])
    if not (x<=t<=y and t%60000==0 and t+60000<=ms() and a[8]=='1' and 0<lo<=min(o,p)<=max(o,p)<=hi and math.isfinite(hi) and 0<=v<math.inf and t not in batch):raise ValueError('invalid')
    batch[t]=a
   if len(batch)!=(y-x)//60000+1:raise ValueError('partial')
   with c:
    for t,a in batch.items():c.execute('insert or ignore into staging values(?,?,?,?)',(s,t,ms(),json.dumps(a)))
    c.execute("update jobs set state='verified',verified=?,error=null where symbol=? and start=?",(len(batch),s,x))
  except Exception as e:
   err=str(e) if str(e).startswith('HTTP ') else type(e).__name__
   status='blocked' if err in ('HTTP 451','HTTP 429','HTTP 403') else 'failed' if n>=2 else 'retry'
   with c:c.execute('update jobs set state=?,error=?,next=? where symbol=? and start=?',(status,err,ms()+30000*2**n,s,x))
   if status=='blocked':break
def main():
 identity();DIR.mkdir(parents=True,exist_ok=True)
 p=argparse.ArgumentParser();p.add_argument('action',choices=['pause','resume','plan','run']);p.add_argument('--symbol',choices=['BTCUSDT','ETHUSDT']);p.add_argument('--day');p.add_argument('--cap',type=int,default=2);a=p.parse_args()
 if a.action=='pause':(DIR/'pause').touch();return
 with (DIR/'worker.lock').open('a+b') as f,contextlib.closing(sqlite3.connect(DIR/'queue.sqlite')) as c:
  msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  c.executescript("""create table if not exists jobs(symbol,start,stop,state,tries,verified,next,error,primary key(symbol,start));
  create table if not exists staging(symbol,t,received,payload,primary key(symbol,t));
  update jobs set state='inspect' where state='running' and tries>=3;""")
  if a.action=='plan':
   for s in ([a.symbol] if a.symbol else ['BTCUSDT','ETHUSDT']):plan(c,s,a.day)
   c.commit()
  if a.action=='resume':(DIR/'pause').unlink(missing_ok=True)
  if a.action in ('run','resume'):run(c,a.cap)
  print(c.execute('select * from jobs').fetchall())
if __name__=='__main__':main()
