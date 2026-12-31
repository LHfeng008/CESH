"""Fixed read adapters. All public times are Unix milliseconds unless a source object says otherwise."""
import concurrent.futures as pool,contextlib,functools,hashlib,json,math,os,subprocess,threading,time,urllib.request as url
from urllib.error import HTTPError
from fastapi import APIRouter,HTTPException
from quality import db,CORE,YA,ROOT,LAB,records,category,quality,ms,date,sources
import psutil
from pathlib import Path
router=APIRouter(prefix='/api/v3')
STATE=ROOT/'control_center/state/phase2b'
PERIODS={'1m':60,'5m':300,'15m':900,'30m':1800,'1h':3600,'4h':14400,'1d':86400,'1w':604800}
SYMS=('BTCUSDT','ETHUSDT')
class NoRedirect(url.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
def read(path):
    with url.build_opener(url.ProxyHandler({}),NoRedirect()).open('http://127.0.0.1:'+path,timeout=7) as r:
        return json.load(r,parse_constant=lambda _:None)
def pick(r,fields):return {k:r.get(k) for k in fields.split()}
def fresh(t,b):return isinstance(t,(int,float)) and -5000<=ms()-t<=b*1000
def chart(symbol,interval):
    bars=read(f'8057/api/tb/klines?exchange=okx&market=spot&symbol={symbol}&interval={interval}&limit=200')
    if not bars:raise ValueError('empty')
    for b in bars:
        if (b['exchange'],b['market'],b['interval'],b['symbol'])!=('okx','spot',interval,symbol):raise KeyError('schema')
        if not all(math.isfinite(b[k]) and b[k]>0 for k in ['open','close','high','low','time','received']):raise ValueError('schema')
    return bars
@router.get('/bars')
def bars(symbol:str='BTCUSDT',interval:str='15m'):
    if symbol not in SYMS or interval not in PERIODS:raise HTTPException(422,'仅支持 BTC/ETH 和登记的八周期')
    try:return chart(symbol,interval)
    except Exception:raise HTTPException(503,'行情离线或字段异常')
def wci():
    # The legacy GET calls migrate(). Use a read transaction instead.
    with db(ROOT/'data/wci.sqlite3') as c:
        return records(c,"""select w.address,w.name,w.study_group,w.priority,w.status,count(o.event_key) fills,max(o.event_time) last_fill,max(o.received_at) received from whale_wallets w left join whale_observations o on w.address=o.address and o.endpoint='userFillsByTime' group by w.address order by w.priority desc,fills desc""")
def movers():
    with db(YA) as c:
        data=records(c,"""with h as (select ex,max(ts) t from snap group by ex)
        select a.ex,a.symbol,a.ts*1000 at,a.price,a.vol_1h,a.oi,a.funding,
        a.price/nullif(b.price,0)-1 change,a.oi/nullif(b.oi,0)-1 oi_change
        from snap a join h on h.ex=a.ex and h.t=a.ts left join snap b on b.ex=a.ex and b.symbol=a.symbol and b.ts=a.ts-3600
        order by abs(change) desc""")
        alerts=records(c,"select ex,symbol,kind,ts*1000 at from alert order by ts desc limit 200")
        return data,alerts
def whales():
    d=read('8794/api/whales')
    return dict(at=int(d['ts']*1000),events=d['events'],positions={k:[dict(symbol=s,quantity=v[0],entry=v[1],pnl=v[2]) for s,v in row['p'].items()] for k,row in d['rows'].items() if 'p' in row})
def histories():
    return [dict(pick(r,'i name address at start days fills events excluded status'),**r.get('results',{}).get('5/60',{})) for r in read('8794/api/history')]
def signal(source,strategy,sym,direction,t,price,ref,evidence,status,reason=None,tf='事件',received=None,expire=None,version=None):
    uid=hashlib.sha256(f'{source}|{strategy}|{sym}|{ref}|{direction}'.encode()).hexdigest()[:24]
    if not t or t>ms()+5000 or not price or price<=0 or not math.isfinite(price):status,reason='bad','时间或价格缺失'
    elif expire and expire<ms():status,reason='invalid',reason or '已超过信号观察窗口'
    return dict(signal_id=uid,symbol=sym,direction=direction,source=source,strategy_id=strategy,strategy_version=version,timeframe=tf,
        signal_time=t,received_at=received,price=price,confidence=None,status=status,invalid_reason=reason,data_quality={'bad':'数据异常','invalid':'历史或失效','wait':'待核验'}.get(status,'源条件满足'),source_event_id=str(ref),evidence=evidence,expires=expire)
def research():
    results=[];events=[]
    for r in read('8057/api/tb/absorption/study')['results']:
        model='CESH-B01' if r['side']=='bottom' else 'CESH-T01'
        results.append(dict(model=model,symbol=r['symbol'],count=r['count'],holdout=r['holdout_count'],horizons=r['horizon_holdout']))
        for e in r['events']:
            t=e['signal_available'];features=e['features']
            events.append(signal('Binance 永续 · 历史',model,r['symbol'],'多' if r['side']=='bottom' else '空',t,e['outcomes'].get('entry'),t,
                dict(features=features,timeline=e.get('signal_timeline'),price_type='历史研究入场价'),'invalid','历史回放，非实时触发','1m'))
    return results,events
def backups():
    result=[]
    for f in sorted(Path("D:/CESH-2A").glob("20*/manifest.json"),reverse=True)[:10]:
        if not f.parent.name.replace("-","").isdigit():continue
        raw=f.read_bytes()
        data=json.loads(raw)
        ok=hashlib.sha256(raw).hexdigest()==(f.parent/'SHA256').read_text().strip()
        result.append(dict(name=f.parent.name,files=len(data),size=sum(v['size'] for v in data.values()),check="通过" if ok else "不匹配"))
    return result
def ops():
    rows=[]
    for f in [STATE/'operator.jsonl',*sorted(STATE.glob('soak-*.jsonl'))[-1:]]:
        if f.exists():
            for l in f.read_text(encoding='utf8').splitlines()[-60:]:
                with contextlib.suppress(Exception):rows.append(json.loads(l))
    return sorted(rows,key=lambda r:-r['at'])
def versions():
    data=[]
    for k,d in [('主平台',ROOT),('巨鲸',LAB)]:
        def git(*args):return subprocess.check_output(['git','-C',str(d),*args],timeout=3,creationflags=0x08000000).decode().strip()
        data.append(dict(name=k,branch=git('branch','--show-current'),commit=git('rev-parse','HEAD'),tags=git('tag').splitlines()))
    return data
def cache(seconds):
    def wrapper(fn):
        lock=threading.Lock();last=0;value=None
        @functools.wraps(fn)
        def get():
            nonlocal last,value
            with lock:
                if time.monotonic()-last>seconds or value is None:
                    value=fn();last=time.monotonic()
                return value
        return get
    return wrapper
@router.get('/quality')
@cache(180)
def checks():return quality()
cache_backups=cache(300)(backups)
study=cache(300)(research)
_history=cache(15)(histories)
_wci=cache(30)(wci)
_versions=cache(60)(versions)
_sources=cache(20)(sources)
def snapshot():
    tasks={'health':lambda:read('8766/health'),'registry':lambda:read('8766/registry'),'history':_history,
        'whale':whales,'opps':lambda:read('8794/api/opportunities'),'lab':lambda:read('8794/api/lab'),
        'pro':lambda:read('8000/api/data-coverage'),'study':study,'wci':_wci,'market':movers,'sources':_sources,'ops':ops,'versions':_versions,'backups':cache_backups,
        'matrix':lambda:read('8057/api/tb/heatmap?exchange=okx&market=spot'),'tbhealth':lambda:read('8057/api/tb/health')}
    for s in SYMS:
        tasks[s]=lambda s=s:chart(s,'1m')
        tasks[s+'events']=lambda s=s:read('8057/api/tb/signals?exchange=okx&market=spot&interval=15m&symbol='+s)
        for kind in ['oi','funding']:
            tasks[s+kind]=lambda s=s,k=kind:read(f'8057/api/tb/{k}?market=perp&exchange=okx&symbol={s}')['observations']
    errors={};data={}
    with pool.ThreadPoolExecutor(8) as ex:
        jobs={k:ex.submit(fn) for k,fn in tasks.items()}
        for k,j in jobs.items():
            try:
                x=j.result()
                if k in ('health','lab','whale','tbhealth') and not isinstance(x,dict):raise ValueError('schema')
                if k=='health' and len(x['modules'])!=16:raise ValueError('schema')
                if k=='lab' and not all(isinstance(x[a],list) for a in ('rows','tests','stats')):raise ValueError('schema')
                if k in ('matrix','opps','history','pro','wci','sources','registry','BTCUSDTevents','ETHUSDTevents') and (not isinstance(x,list) or not all(isinstance(v,dict) for v in x)):raise ValueError('schema')
                if k=='matrix' and (not x or any('interval' not in a for a in x)):raise ValueError('empty')
                data[k]=x
            except Exception as e:
                errors[k]=category('HTTP '+str(e.code) if isinstance(e,HTTPError) else 'schema' if isinstance(e,(KeyError,TypeError)) else str(e))
    health=data.get('health',{})
    modules=health.get('modules') or [dict(x,status='gray',last_error='健康服务离线') for x in data.get('registry',[]) or json.loads((ROOT/'cesh/registry.json').read_text(encoding='utf-8-sig'))['modules']]
    for r in modules:
        for proc in r.get('processes',[]):
            with contextlib.suppress(Exception):proc['since']=int(psutil.Process(proc['pid']).create_time()*1000)
    for row in modules:
        if row['module_id']=='cc' and row.get('http')==200:
            row['version']='3.0 / 3A.1'
            row['last_success_at']=ms()
    data['modules']=modules
    research_rows,signals=data.pop('study',([],[]));signals=list(signals);data['models']=research_rows
    whale=data.get('whale',{});at=whale.get('at')
    for r in data.get('opps',[]):
        try:
            tag=r['tag'];expire=int(r['expires']*1000)
            st='long' if r['side']==1 else 'short'
            if tag!='已通过跟单验证':st={'风险过高':'invalid','数据不足':'bad'}.get(tag,'wait')
            if not fresh(at,300) or not r.get('current') or str(r.get('i')) not in whale.get('positions',{}):st='bad'
            signals.append(signal('Hyperliquid 永续','Whale V0.3',r['coin'],'多' if r['side']==1 else '空',r['t'],r['price'],str(r['i'])+'-'+str(r.get('tid') or r['detected']),r,st,
                '缺少新鲜扫描' if not fresh(at,300) else r.get('why') if st not in ('long','short') else None,received=int(r['detected']*1000),expire=expire,version='0.3'))
        except Exception:errors['opps']='字段变化'
    for r in whale.get('events',[]):
        try:
            tag=r['tag'];t=int(r['t']*1000);st='invalid' if tag=='过期' else 'wait' if fresh(at,300) else 'bad'
            signals.append(signal('Hyperliquid 持仓','持仓变动',r['c'],'多' if tag=='偏多' else '空' if tag=='偏空' else '观察',t,r['px'],str(r['i'])+'-'+str(t),r,st,r['reason'],received=t,expire=t+900000,version='0.3'))
        except Exception:errors['whale']='字段变化'
    data['movers'],alerts=data.pop('market',([],[]))
    for a in alerts:signals.append(signal(a['ex']+' 永续','yaobi · '+a['kind'],a['symbol'],'观察',a['at'],None,a['at'],a,'wait',tf='1h',expire=a['at']+3600000))
    for s in SYMS:
        events=data.pop(s+'events',[])
        newest={(e.get('strategy'),e.get('side'),e.get('pivot_time')):e for e in events if isinstance(e,dict)}
        for e in events:
            try:
                t=e['time'];side='多' if e['side']=='bottom' else '空'
                latest=newest[(e['strategy'],e['side'],e['pivot_time'])] is e
                st='invalid' if not latest or e['stage'] in ('INVALIDATED','EXPIRED') else 'info' if e['stage']=='RETEST' else 'wait'
                lifetime=(e.get('window',5)+1 if e['stage']=='STEP_1' else 31)*900000
                if not data.get(s) or not fresh(data[s][-1]['received'],180) or not fresh(data[s][-1]['time'],240):st='bad'
                signals.append(signal('OKX 现货','顶底 '+e['strategy'],s,side,t,e['price'],f"{t}-{e['stage']}-{e['pivot_time']}",e,st,
                    '形态观察，非正式触发' if st=='wait' else '源失效或行情异常','15m',expire=t+lifetime))
            except Exception:errors[s]='字段变化'
    data['signals']=sorted({s['signal_id']:s for s in signals}.values(),key=lambda x:-(x['signal_time'] or 0))
    data['bars_clock']={sym:items[-1]['received'] for sym in SYMS if (items:=data.get(sym))}
    import market_hub
    if market_hub.enabled:market_hub.protect(data)
    from business import annotate
    data['signals']=[dict(x) for x in data['signals']]
    import alpha_api
    try:alpha_api.enrich(data)
    except Exception as e:errors['alpha']=type(e).__name__
    return annotate(dict(data,at=ms(),errors=errors))
@cache(3)
def view():return snapshot()
from fastapi import Response
def response(data):
    return Response(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),media_type='application/json',headers={'Cache-Control':'no-store'})
@router.get('/snapshot')
def snapshot_http():return response(view())
@router.get('/refresh')
def refresh():return response(snapshot())
