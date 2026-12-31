"""Durable scans, immutable decision snapshots, state history and bounded labels."""
from .universe import *
from .signal_engine import STRATEGIES
import hashlib
CONFIG=Path(__file__).with_name('settings.json')
def dump(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def settings(c):
 cfg=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
 for k in STRATEGIES:
  row=c.execute('select onoff from switches where id=?',(k,)).fetchone()
  spec=cfg[k]
  if row:spec['enabled']=bool(row[0])
  spec['version']=cfg['version']+'-'+hashlib.sha256(dump([spec,cfg['oi_max_age'],cfg['funding_max_age']]).encode()).hexdigest()[:10]
  c.execute('insert or ignore into versions values(?,?,?,?)',(k,spec['version'],now(),dump(spec)))
 return cfg
def toggle(k,on):
 if k not in STRATEGIES or type(on)!=bool:raise ValueError('invalid')
 with contextlib.closing(connect()) as c,c:
  c.execute('insert or replace into switches values(?,?,?)',(k,int(on),now()))
  settings(c)
def save(c,cut,symbol,key,spec,stage,reason,features,price,stamp):
 quality='BLOCKED' if stage in ('DATA_BLOCKED','ERROR') else 'PARTIAL' if any(v is None for v in features.values()) else 'OK'
 signal=stage in ('CONFIRMED','EARLY','BREAKOUT','BUILDING','FIRST_WAVE')
 r=c.execute('insert or ignore into result values(?,?,?,?,?,?,?,?,?,?,?,?)',(cut,symbol,key,spec['version'],stage,reason,quality,int(signal),int(stage not in ('ERROR','DATA_BLOCKED')),stamp,price,dump(features)))
 if r.rowcount:
  c.execute('insert or ignore into lifecycle values(?,?,?,?,?,?)',(key+'/'+symbol,stamp,stage,reason,symbol,key))
  if key=='AH05' and (symbol.split('-')[0] in ('LAB','RAVE','BTW','AT','FIGHT') or stage in ('CONTROL','FAILED')):
   c.execute('insert or ignore into cases values(?,?,?,?)',(symbol,stage,cut,dump(features)))
def track(c,sym,cut,bars):
 if not bars:return
 by_time={v[0]:v for v in bars}
 for row in c.execute('select cut,strategy,created,price,evidence from result where symbol=? and candidate=1 and cut<? and cut>=?',(sym,cut,cut-9*86400000)).fetchall():
  start,key,t,price,evidence=row
  uid=f'{key}/{sym}/{start}';base=((t+STEP-1)//STEP)*STEP
  for minutes in (15,30,60,240,720,1440,4320,10080):
   horizon=base+minutes*60000
   if horizon>cut or c.execute('select 1 from outcomes where id=? and horizon=?',(uid,minutes)).fetchone():continue
   if minutes>=4320:
    for r in c.execute("select payload from source where kind='15m' and symbol=? and cut>? and cut<=? order by cut",(sym,base,cut)):
     for x in payload(r[0]):
      if base<=int(x[0])<horizon and str(x[8])=='1':
       by_time[int(x[0])]=(int(x[0]),*map(float,x[1:5]))
   path=[by_time.get(x) for x in range(base,horizon,STEP)]
   if not all(path):continue
   hi=max(path,key=lambda x:x[2]);lo=min(path,key=lambda x:x[3])
   invalid=c.execute("select reason from result where symbol=? and strategy=? and cut>? and created<=? and stage in ('FAILED','EXPIRED','RISK','OVERHEATED') order by cut limit 1",(sym,key,start,horizon)).fetchone()
   values=dict(change=path[-1][4]/price-1,mfe=hi[2]/price-1,mae=lo[3]/price-1,
    high_bar_ms=hi[0]-t,low_bar_ms=lo[0]-t,invalid_reason=invalid[0] if invalid else None,roundtrip_bps=json.loads(evidence).get('roundtrip_bps'))
   c.execute('insert or ignore into outcomes values(?,?,?,?)',(uid,minutes,now(),dump(values)))
def trace_terminal(data):
 """Only observed states. A missing row is not proof of expiry."""
 rows=[x for x in data.get('signals',[]) if x.get('source')!='OKX Alpha']
 if not rows:return
 with contextlib.closing(connect()) as c,c:
  c.execute('create table if not exists observed(id primary key,status,last,expires,symbol,strategy)')
  old={r[0]:r for r in c.execute('select * from observed')}
  t=data['at']
  for x in rows:
   uid=x['signal_id'];r=old.pop(uid,None)
   if r and r['last']>=t:continue
   if not r or r['status']!=x['status']:
    c.execute('insert or ignore into lifecycle values(?,?,?,?,?,?)',(uid,t,x['status'],x.get('invalid_reason'),x['symbol'],x['strategy_id']))
   c.execute('insert or replace into observed values(?,?,?,?,?,?)',(uid,x['status'],t,x.get('expires'),x['symbol'],x['strategy_id']))
  if data.get('errors'):return
  for uid,r in old.items():
   if r['last']>=t:continue
   state='expired_by_clock' if r['expires'] and r['expires']<=t else 'left_window'
   if r['status']==state:continue
   c.execute('insert or ignore into lifecycle values(?,?,?,?,?,?)',(uid,t,state,'上游窗口未返回，非成交证明',r['symbol'],r['strategy']))
   c.execute('update observed set status=?,last=? where id=?',(state,t,uid))
