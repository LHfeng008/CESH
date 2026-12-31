"""Snapshot fan-out. All upstream inputs are local and read-only."""
from quality import *
import os,subprocess,threading
from repair_queue import DIR,TB
from fastapi import APIRouter
router=APIRouter(prefix='/api/v3')
enabled=os.getenv('CESH_MARKET_HUB','1')!='0'
def grade(t,ttl,issue=None):
 if issue=='451':return 'RESTRICTED'
 if issue=='offline':return 'UNAVAILABLE'
 if not t:return 'MISSING'
 if not -5000<=ms()-t<=ttl*1000:return 'STALE'
 return 'DEGRADED' if issue else 'HEALTHY'
def item(kind,exchange,market,inst,symbol,tf,t,recv,source,value,ttl,closed=None,issue=None):
 quality=grade(t,ttl,issue)
 if value is None and quality not in ['UNAVAILABLE','RESTRICTED']:quality='MISSING'
 return dict(kind=kind,exchange=exchange,market_type=market,instrument_id=inst,symbol=symbol,timeframe=tf,event_time=t,received_time=recv,source=source,data_quality=quality,is_closed=closed,is_backfilled=False,value=value)
def distribute(d):
 events=[];ws=d.get('tbhealth',{}).get('websockets',{})
 with db(TB) as c:
  for ex in ('okx','binance'):
   for market in ('spot','perp'):
    sock=ws.get(ex+'/'+market,{})
    for sym in ('BTCUSDT','ETHUSDT'):
     inst=sym if ex=='binance' else sym[:3]+'-USDT'+('-SWAP' if market=='perp' else '')
     for tf,width in [('1m',60),('5m',300),('15m',900),('30m',1800),('1h',3600),('4h',14400),('1d',86400),('1w',604800)]:
      row=c.execute('select * from bars where exchange=? and market=? and symbol=? and interval=? order by time desc limit 1',(ex,market,sym,tf)).fetchone()
      issue=None if sock.get('connected') and grade(sock.get('last'),35)=='HEALTHY' else 'ws'
      r=dict(row) if row else {}
      b=item('kline',ex,market,inst,sym,tf,r.get('time'),r.get('received'),'tb/'+r.get('transport','unknown'),{k:r[k] for k in ['open','high','low','close','volume']} if row else None,width+90,bool(r.get('confirmed')) if row else None,issue)
      if row and grade(r['received'],120)=='STALE':b['data_quality']='STALE'
      events.append(b)
      if row and tf=='1m':
       events.append(dict(b,kind='volume',value=r['volume']))
       if r['buy'] is not None:
        events.extend([dict(b,kind='buy',value=r['buy']),dict(b,kind='sell',value=r['volume']-r['buy'])])
 with db(CORE) as c:
  for jid,name,sym,cycle in c.execute("select id,name,asset,cadence_seconds from collection_jobs where ends_at is null"):
   ex,_,kind=name.split('/',2)
   keys={'mark':[('mark','markPrice'),('index','indexPrice')],'oi':[('oi','oi' if ex=='OKX' else 'openInterest')],'book':[('depth',None)],'trades':[('last','px' if ex=='OKX' else 'price')],'funding':[('funding','fundingRate')],'taker':[('buy','buyVol'),('sell','sellVol')]}
   if kind not in keys:continue
   r=c.execute("select event_time/1000,received_at/1000,values_json from feed_observations not indexed where job_id=? and data_status!='TEST' order by id desc limit 1",(jid,)).fetchone()
   t,recv,raw=r or (None,None,'{}');payload=json.loads(raw)
   market='perp' if sym.endswith('SWAP') or ex=='BinanceUSD' else 'future' if sym[-6:].isdigit() else 'spot'
   for k,key in keys[kind]:
    val=payload.get(key) if key else {x:payload.get(x) for x in ['bids','asks']}
    events.append(item(k,'okx' if ex=='OKX' else 'binance',market,sym,sym,'5m' if kind=='taker' else 'event',t,recv,name,val,cycle*2+30))
 for r in d.get('movers',[]):
  events.append(item('snapshot',r['ex'],'perp',r['symbol'],r['symbol'],'1h',r['at'],None,'yaobi/snap',r['price'],4500,True))
 for e in d.get('whale',{}).get('events',[]):
  events.append(item('whale', 'hyperliquid','perp',e['c'],e['c'],'event',int(e['t']*1000),None,'8794/whales',dict(price=e.get('px'),action=e.get('op')),900))
 events.append(item('liquidation','binance','perp','BTCUSDT','BTCUSDT','event',None,None,'未接入',None,60))
 if d.get('alpha'):
  a=d['alpha']
  events.append(item('alpha_scan','okx','perp','USDT-SWAP','OKX 研究池','15m',a['cut'],a['ended'],'Alpha Hunter',a['calculated'],1800,True,None if a['status']=='complete' else 'processing'))
 return events
def protect(d):
 for s in d['signals']:
  if s['status'] not in ('long','short'):continue
  if not s.get('expires') or s['expires']<=ms() or not s.get('signal_time') or s['signal_time']>ms()+5000:
   s.update(status='invalid',invalid_reason='信号时间无效或已过期',data_quality='历史或失效')
  elif grade(d.get('whale',{}).get('at'),300)!='HEALTHY' or not s['evidence'].get('current'):
   s.update(status='bad',invalid_reason='缺少新鲜仓位依据',data_quality='数据异常')
 return d
def tasks():
 f=DIR/'queue.sqlite'
 if not f.exists():return []
 with db(f) as c:return [dict(r,paused=(DIR/'pause').exists(),expected=(r['stop']-r['start'])//60000+1) for r in c.execute('select * from jobs')]
def trail():
 out=[]
 for f in sorted((ROOT/'control_center/state/phase2b').glob('soak-*.jsonl')):
  z=[json.loads(s) for s in f.read_text().splitlines() if s.endswith('}')]
  if z:out.append(dict(start=z[0]['at'],last=z[-1]['at'],samples=len(z),pid=z[-1]['pid'],progress=round((z[-1]['at']-z[0]['at'])/2592000,2),status='中断或已结束' if ms()-z[-1]['at']>130000 else '观察中'))
 return out
_lock=threading.Lock()
_live={}
def runtime():
 global _live
 with _lock:
  if ms()-_live.get('at',0)>45000:
   _live=json.loads(subprocess.check_output([ROOT/'.venv/Scripts/python.exe','-B','-X','utf8',Path(__file__).with_name('live_check.py')],timeout=18,creationflags=0x08000000))
  return _live
def record_runtime():
 result=runtime()
 DIR.mkdir(exist_ok=True,parents=True)
 with (DIR/'runtime.jsonl').open('a',encoding='utf8') as f:
  f.write(json.dumps(dict(at=result['at'],runtime=result['runtime']))+'\n')

@router.get('/hub')
def hub():
 from terminal import view
 d=view();errors={};result={}
 for k,func in [('events',lambda:distribute(d)),('queue',tasks),('progress',trail),('analysis',lambda:__import__('business').recent_runtime() | {'metrics':_live.get('metrics',[])})]:
  try:result[k]=func()
  except Exception as e:errors[k]=type(e).__name__
 return dict(result,at=ms(),errors=errors,ws=d.get('tbhealth',{}).get('websockets',{}),faults=d.get('tbhealth',{}).get('faults',[]))
