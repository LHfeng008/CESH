"""Local research interface. Only boolean research switches accept writes."""
import json,contextlib,sys,threading,time
from pathlib import Path
from fastapi import APIRouter,HTTPException,Request
from quality import db,ROOT,records,ms
if str(ROOT) not in sys.path:sys.path.append(str(ROOT))
from cesh.alpha.signal_store import DB,STEP,CONFIG,STRATEGIES,toggle,trace_terminal
from cesh.alpha.universe import payload
from cesh.alpha.features import series
router=APIRouter(prefix='/api/v3/alpha')
def catalog(c):
 cfg=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
 overrides=dict(c.execute('select id,onoff from switches'))
 for k in STRATEGIES:
  cfg[k]['enabled']=bool(overrides.get(k,cfg[k]['enabled']))
 return cfg
def categories(c,cut):
 row=c.execute("select payload from source where kind='universe' and cut=?",(cut,)).fetchone()
 return {x['instId']:x.get('instCategory') for x in payload(row[0])} if row else {}

def summary(c,cut=None,history=False):
 runs=records(c,'select cut,planned,started,ended,total,status,error from runs order by cut desc limit 96')
 if not runs:return dict(runs=[],rows=[],config=catalog(c),stages=[],next=(ms()//STEP+1)*STEP)
 cut=cut or runs[0]['cut']
 r=next((r for r in runs if r['cut']==cut),None)
 if not r:raise HTTPException(404,'批次不存在或超过展示窗口')
 cfg=catalog(c)
 current=json.loads(c.execute('select config from runs where cut=?',(cut,)).fetchone()[0])
 groups=records(c,"""select strategy,stage,count(*) n,sum(computed) calculated,sum(candidate) candidates
 from result where cut=? group by strategy,stage order by strategy,n desc""",(cut,))
 reasons=records(c,"select strategy,reason,count(*) n from result where cut=? group by strategy,reason order by n desc",(cut,))
 counts=dict(c.execute("""select 'processed',count(distinct symbol) from result where cut=?
 union all select 'valid',count(distinct symbol) from result where cut=? and json_extract(evidence,'$.n15')>=21
 union all select 'calculated',count(distinct symbol) from result where cut=? and computed=1
 union all select 'failed',count(*) from failures where cut=?""",(cut,cut,cut,cut)))
 scan=records(c,"""select strategy,count(*) checked,sum(computed) calculated,sum(candidate) candidates,
 sum(stage='DATA_BLOCKED') blocked,sum(stage='ERROR') failed,max(created) last_run,
 max(case when stage='ERROR' then reason end) last_error from result where cut=? group by strategy""",(cut,))
 strategies=[]
 for k in STRATEGIES:
  m=next((v for v in scan if v['strategy']==k),{})
  strategies.append(dict(current[k],**m,id=k,next_enabled=cfg[k]['enabled'],next_run=runs[0]['cut']+STEP+cfg['grace_seconds']*1000))
 rows=records(c,"""select cut,symbol,strategy,version,stage,reason,quality,candidate,computed,created,price
 from result where cut=? order by candidate desc,computed desc,stage,symbol""",(cut,))
 if history:
  rows=records(c,'''select cut,symbol,strategy,version,stage,reason,quality,candidate,computed,created,price
   from result where candidate=1 and cut between ? and ? order by cut desc,created desc limit 5000''',(runs[-1]['cut'],cut))
 pools={i:categories(c,i) for i in set(x['cut'] for x in rows)}
 for x in rows:
  x['asset']={'1':'加密','3':'股票','4':'商品'}.get(pools[x['cut']].get(x['symbol']),'未知')
 if history:rows=[x for x in rows if x['asset']=='加密']
 return dict(crypto_only=current.get('asset_category')=='1',runs=runs,run=r,strategies=strategies,rows=rows,counts=counts,stages=groups,reasons=reasons,
             next=max((ms()//STEP)*STEP,runs[0]['cut']+STEP)+cfg['grace_seconds']*1000)
@router.get('')
def status(cut:int=0,history:bool=False):
 if not DB.exists():raise HTTPException(503,'研究数据库尚未初始化')
 with db(DB) as c:return summary(c,cut,history)
@router.get('/detail')
def detail(cut:int,symbol:str,strategy:str):
 with db(DB) as c:
  row=c.execute('select * from result where cut=? and symbol=? and strategy=?',(cut,symbol,strategy)).fetchone()
  if not row:raise HTTPException(404,'没有对应记录')
  item=dict(row);item['evidence']=json.loads(item['evidence'])
  r=c.execute("select payload,received from source where kind='15m' and symbol=? and cut=?",(symbol,cut)).fetchone()
  raw=payload(r[0]) if r else []
  bars=[dict(time=t,open=o,high=h,low=l,close=p,volume=v,confirmed=True,received=r[1]) for t,o,h,l,p,v,b in series(raw,cut,STEP)]
  prev=records(c,'select at,status,reason from lifecycle where id=? order by at desc limit 200',(strategy+'/'+symbol,))
  labels={m:json.loads(payload) for m,payload in c.execute('select horizon,outcome from outcomes where id=?',(f'{strategy}/{symbol}/{cut}',))}
  return dict(row=item,bars=bars,raw=[x for x in raw if int(x[0])+STEP<=cut and str(x[8])=='1'][:5],timeline=prev,
   horizons=[dict(minutes=m,result=labels.get(m),state='已成熟' if m in labels else '非研究信号' if not item['candidate'] else '待成熟' if ((item['created']+STEP-1)//STEP)*STEP+m*60000>ms() else '待核验或缺柱') for m in (15,30,60,240,720,1440,4320,10080)])
@router.post('/switch')
async def switch(request:Request):
 if request.headers.get('origin') not in ('http://127.0.0.1:8765','http://localhost:8765') or request.headers.get('x-cesh-research')!='1':
  raise HTTPException(403,'只允许本机同源操作')
 try:
  body=await request.json()
  if set(body)!={'id','enabled'}:raise ValueError()
  toggle(body['id'],body['enabled'])
 except (ValueError,KeyError,TypeError):raise HTTPException(422,'仅允许已登记策略及布尔开关')
 return dict(ok=True)
def enrich(data):
 if not DB.exists():return
 with db(DB) as c:
  r=c.execute('select cut,total,status,started,ended from runs order by cut desc limit 1').fetchone()
  if not r:return
  n=c.execute('select count(distinct symbol) from result where cut=? and computed=1',(r['cut'],)).fetchone()[0]
  data['alpha']=dict(r,calculated=n)
  signals=records(c,"""select cut,symbol,strategy,version,stage,reason,quality,price,created from result
     where cut=? and candidate=1 order by created desc""",(r['cut'],))
  assets=categories(c,r['cut'])
 for x in signals:
  if assets.get(x['symbol'])!='1':continue
  key=f"{x['strategy']}/{x['symbol']}/{x['cut']}"
  data['signals'].append(dict(signal_id=key,symbol=x['symbol'],direction='研究',source='OKX Alpha',strategy_id=x['strategy'],strategy_version=x['version'],
   timeframe='15m',signal_time=x['created'],received_at=x['created'],price=x['price'],confidence=None,status='info' if x['cut']+STEP>ms() else 'invalid',invalid_reason=x['reason'],
   data_quality=x['quality'],source_event_id=key,evidence=x,expires=x['cut']+STEP))
 data['signals'].sort(key=lambda s:-(s.get('signal_time') or 0))
def record():
 from terminal import view
 if DB.exists():trace_terminal(view())
