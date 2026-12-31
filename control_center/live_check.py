"""Read-only shadow evaluation. No broker, notifications or writes to market stores."""
from quality import *
import sys,math
sys.path.insert(0,str(ROOT))
from top_bottom.absorption import Market,evaluate,Settings
from top_bottom.research import indicators
import pandas as pd
TB=ROOT/'top_bottom/state/tb.sqlite3'
def check():
 frames={};metrics=[];inputs={};required=Settings().lookback+1
 with db(TB) as c:
  for s in ['BTCUSDT','ETHUSDT']:
   rows=records(c,"select * from bars where exchange='binance' and market='perp' and symbol=? and interval='1m' and confirmed=1 and end<=? order by time desc limit 30000",(s,ms()))[::-1]
   valid=[r for r in rows if r['received']>=r['end'] and r['end']==r['time']+60000 and r['time']%60000==0 and r['buy']!=None and 0<=r['buy']<=r['volume'] and r['trades']!=None and 0<r['low']<=min(r['open'],r['close'])<=max(r['open'],r['close'])<=r['high']]
   tail=[]
   for v in reversed(valid):
    if tail and v['end']!=tail[-1]['time']:break
    tail.append({k:t for k,t in v.items() if k!='raw'})
   inputs[s]=tail[::-1]
   if len(valid)>20:frames[s]=Market(pd.DataFrame(valid),s)
   for interval in ['1m','5m','15m','30m','1h','4h','1d','1w']:
    seq=records(c,"select * from bars where exchange='okx' and market='spot' and symbol=? and interval=? order by time desc limit 601",(s,interval))[::-1]
    if not seq:continue
    closed=[b for b in seq if b['confirmed']][-600:]
    if not closed:continue
    row=closed[-1];x=indicators(closed)[-1];h=[]
    for v in reversed(closed):
     if h and h[-1]['time']!=v['end']:break
     h.append(v)
    a=pd.DataFrame(h[::-1]);p=a.close
    def smooth(series,n,alpha):
     if len(series)<n:return None
     return float(pd.concat([pd.Series([series.iloc[:n].mean()]),series.iloc[n:]]).ewm(alpha=alpha,adjust=False).mean().iloc[-1])
    diff=p.diff().dropna();gain=smooth(diff.clip(lower=0),14,1/14);loss=smooth((-diff).clip(lower=0),14,1/14)
    ref=dict(rsi14=None if gain is None else 50 if gain+loss==0 else 100*gain/(gain+loss),ema20=smooth(p,20,2/21),ema50=smooth(p,50,2/51),volume_ratio=None)
    if len(h)>20 and (base:=a.volume.iloc[-21:-1].mean()):ref['volume_ratio']=float(row['volume']/base)
    ok=all(v is not None and x[k]!=None and math.isclose(v,x[k],rel_tol=1e-7,abs_tol=1e-7) for k,v in ref.items())
    metrics.append(dict(symbol=s,interval=interval,received=seq[-1]['received'],end=row['end'],continuous=len(h),volume=row['volume'],valid=ok,closed=all(b['end']<=b['received'] and b['end']<=ms() for b in closed),**ref))
 out=[]
 for s,other in [('BTCUSDT','ETHUSDT'),('ETHUSDT','BTCUSDT')]:
  data=frames.get(s);peer=frames.get(other)
  for side in ('bottom','top'):
   r=dict(symbol=s,strategy='CESH-B01' if side=='bottom' else 'CESH-T01',ran=False,reason='数据缺失')
   out.append(r)
   left,right=inputs[s],inputs[other]
   sync=min(len(left),len(right)) if left and right and left[-1]['end']==right[-1]['end'] else 0
   r.update(required_bars=required,available_bars=data.n if data else len(left),continuous_bars=len(left),synchronized_bars=sync,missing_bars=max(0,required-sync),last_closed_bar=left[-1]['end'] if left else None,last_evaluation_time=None,next_evaluation_time=ms()+60000)
   if data is None or peer is None:continue
   end=int(data.time[-1])+60000;r['end']=end
   if not 0<=ms()-end<95000:r['reason']='数据过期';continue
   if sync<required:r['reason']='缺少同步连续 181 根已收线';continue
   try:
    e=evaluate(data,peer,data.n-1,side)
    flags=e['initial_flags']
    r.update(last_evaluation_time=ms(),features=e['features'],heat=e['mtf'],invalidation='收线越过尖峰或超过原模型等待上限',max_wait=Settings().max_wait)
    r.update(ran=True,flags=flags,stages=[v['stage'] for v in e['events']],qualified=bool(e['qualified']),available=e['mtf']['available'])
    r['reason']=next((msg if flags[k]==False else '数据不足 · '+k for k,msg in [('volume','成交量不足'),('wick','影线条件不满足'),('sweep_reclaim','未扫回'),('absorption','主动成交结构不满足'),('mtf','多周期条件不满足')] if not flags[k]),'研究触发，等待复核' if e['qualified'] else '确认不足')
   except Exception as exc:r['reason']='运行错误 '+type(exc).__name__
 for r in out:
  r['blocked_reason']=None if r['ran'] else r['reason']
  r['state']=('触发' if r.get('qualified') else '已计算未触发') if r['ran'] else '计算异常' if r['reason'].startswith('运行错误') else '等待数据'
  if r['ran']:
   import hashlib
   raw=json.dumps({k:v[-required:] for k,v in inputs.items()},sort_keys=True,separators=(',',':')).encode()
   r['input_digest']=hashlib.sha256(raw).hexdigest()
   folder=ROOT/'control_center/state/phase2c1/inputs'
   folder.mkdir(parents=True,exist_ok=True)
   dest=folder/(r['input_digest']+'.json')
   if not dest.exists():dest.write_bytes(raw)
 return dict(at=ms(),runtime=out,metrics=metrics)
if __name__=='__main__':print(json.dumps(check(),default=lambda v:v.item(),allow_nan=False))
