"""UTC close scheduler for research only. One local writer, one batch per UTC slot."""
from .universe import *
from .features import series,common
from .signal_engine import evaluate
from .signal_store import settings,save,track,CONFIG,dump,STRATEGIES
import traceback
def frozen_funding(cut):
 def snapshot():
  with contextlib.closing(connect(YA,True)) as c:
   return {s:[t*1000,rate] for s,t,rate in c.execute("""select symbol,ts,funding from snap where ex='okx' and ts<=? and ts>? order by ts""",(cut//1000,cut//1000-7200))}
 return source('yaobi-funding','*',cut,snapshot)[1]
def kline(sym,bar,cut):
 width=STEP if bar=='15m' else 60000
 if sym in ('BTC-USDT-SWAP','ETH-USDT-SWAP'):
  def hub_rows():
   with contextlib.closing(connect(TB,True)) as c:
    return [json.loads(r[0]) for r in c.execute("""select raw from bars where exchange='okx' and market='perp' and symbol=? and interval=? and confirmed=1 and end<=? order by time desc limit 300""",(sym[:3]+'USDT',bar,cut))]
  rec,raw=source(bar,sym,cut,hub_rows)
 else:rec,raw=candles(sym,bar,cut,300 if bar=='15m' else 150)
 return series(raw,cut,width),rec
def get_context(sym,cut,cfg,oi,old,funding):
 t,val=oi.get(sym,[None,None]);pt,prev=old.get(sym,[None,None]);ft,fr=funding.get(sym,[None,None])
 ok=t and pt and prev and val and 0<t-pt<=STEP*1.5 and -60000<=cut-t<=120000 and -60000<=cut-STEP-pt<=cfg['oi_max_age']*1000 and 0<=now()-t<=cfg['oi_max_age']*1000
 if t and t>now():ok=False
 return dict(oi_time=t,oi=val,prior_oi_time=pt,prior_oi=prev,oi_change=val/prev-1 if ok else None,
             funding_time=ft,funding=fr if ft and 0<=now()-ft<=cfg['funding_max_age']*1000 else None)
def one(sym,cut,cfg,context,deadline):
 if now()>deadline:return
 btc,oi,old,funding,listing=context
 errors=[]
 def fetch(fn,default):
  try:return fn()
  except Exception as exc:
   errors.append(type(exc).__name__)
   return default
 b,received=fetch(lambda:kline(sym,'15m',cut),([],None))
 m,mrec=fetch(lambda:kline(sym,'1m',cut),([],None)) if cfg['AH02']['enabled'] else ([],None)
 day=cut//86400000*86400000
 daily=fetch(lambda:series(candles(sym,'1Dutc',day,92)[1],day,86400000),[]) if cfg['AH01']['enabled'] or cfg['AH05']['enabled'] else []
 f=common(b,m,btc)
 f.update(get_context(sym,cut,cfg,oi,old,funding),close_time=cut,listing=listing[sym],received=received,minute_received=mrec,source='OKX SWAP',n15=len(b),n1=len(m),nd=len(daily),roundtrip_bps=cfg['roundtrip_bps'],errors=errors)
 with contextlib.closing(connect()) as c:
  older=c.execute("select evidence from result where symbol=? and cut=? limit 1",(sym,cut-STEP)).fetchone()
  prior=json.loads(older[0]) if older else {}
  fr=f.get('funding');old_fr=prior.get('funding')
  f['funding_delta']=fr-old_fr if fr is not None and old_fr is not None else None
  f['prior_oi_change']=prior.get('oi_change')
  prev=c.execute("select stage,evidence,version from result where strategy='AH04' and symbol=? and cut=?",(sym,cut-STEP)).fetchone()
  previous=None
  if prev and prev[2]==cfg['AH04']['version'] and 'wave' in json.loads(prev[1]):previous=dict(stage=prev[0],wave=json.loads(prev[1])['wave'])
  output=[]
  for k in STRATEGIES:
   spec=cfg[k];features=dict(f)
   if not spec['enabled']:continue
   try:
    stage,reason=evaluate(k,spec,b,daily,features,previous)
   except Exception as exc:stage,reason='ERROR',type(exc).__name__
   output.append((k,spec,stage,reason,features))
  if now()>deadline:return
  with c:
   for k,spec,stage,reason,features in output:save(c,cut,sym,k,spec,stage,reason,features,b[-1][4] if b else None,now())
   track(c,sym,cut,b)
def batch(cut):
 if cut%STEP or now()<cut:raise ValueError('close required')
 with contextlib.closing(connect()) as c:
  row=c.execute('select * from runs where cut=?',(cut,)).fetchone()
  if row and row['status']!='running':return
  with c:
   cfg=json.loads(row['config']) if row else settings(c)
   c.execute("insert or ignore into runs values(?,?,?,null,0,'running',?,null)",(cut,cut+cfg['grace_seconds']*1000,now(),dump(cfg)))
  deadline=cut+cfg['timeout_seconds']*1000
  try:
   if shutil.disk_usage(DIR).free<3*1024**3:raise RuntimeError('low free disk')
   listing=instruments(cut,cfg.get('asset_category'))
   if not listing:raise RuntimeError('empty eligible universe')
   oi=interest(cut)
   with c:c.execute('update runs set total=? where cut=?',(len(listing),cut))
   back=c.execute("select payload from source where kind='oi' and cut=?",(cut-STEP,)).fetchone()
   old={d['instId']:[int(d['ts']),float(d['oiCcy'])] for d in json.loads(back[0]) if d.get('oiCcy')} if back else {}
   funding=frozen_funding(cut)
   try:btc=kline('BTC-USDT-SWAP','15m',cut)[0]
   except Exception:btc=[]
   ctx=btc,oi,old,funding,listing
   done={r[0] for r in c.execute('select distinct symbol from result where cut=?',(cut,))}
   keys=sorted(set(listing)-done,key=lambda s:(s.split('-')[0] not in ('BTC','ETH','LAB','RAVE','AT','BTW','FIGHT'),s))
   enabled=sum(cfg[k]['enabled'] for k in STRATEGIES)
   if enabled:
    with concurrent.futures.ThreadPoolExecutor(7) as pool:
     work={pool.submit(one,s,cut,cfg,ctx,deadline):s for s in keys}
     for fut in concurrent.futures.as_completed(work):
      if fut.exception():
       with c:c.execute('insert into failures values(?,?,?,?,?)',(now(),cut,work[fut],'worker',type(fut.exception()).__name__))
   count=c.execute('select count(*) from result where cut=?',(cut,)).fetchone()[0]
   status='complete' if count==len(listing)*enabled else 'incomplete'
   with c:c.execute('update runs set status=?,ended=? where cut=?',(status,now(),cut))
  except Exception as exc:
   with c:c.execute("update runs set status='failed',ended=?,error=? where cut=?",(now(),type(exc).__name__+' '+str(exc)[:100],cut))
   raise
def serve():
 init()
 with lock('scanner'):
  while not (DIR/'stop.request').exists():
   cfg=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
   t=now();cut=t//STEP*STEP
   with contextlib.closing(connect()) as c,c:
    c.execute("update runs set status='timeout',ended=? where status='running' and cut<?",(t,cut))
    status=c.execute('select status from runs where cut=?',(cut,)).fetchone()
   if (not status or status[0]=='running') and cut+cfg['grace_seconds']*1000<=t<cut+cfg['timeout_seconds']*1000:
    try:batch(cut)
    except Exception as exc:print(type(exc).__name__,flush=True)
   time.sleep(3)
if __name__=='__main__':serve()
