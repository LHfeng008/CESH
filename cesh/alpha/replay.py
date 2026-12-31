"""Re-evaluate archived decisions locally without querying any live services."""
import contextlib,json,sys
from .universe import connect,STEP,payload
from .features import series,common
from .signal_engine import evaluate
DAY=86400000

def replay(c,cut):
    run=c.execute("select config from runs where cut=? and status='complete'",(cut,)).fetchone()
    if not run:raise ValueError('complete scan required')
    cfg=json.loads(run[0])
    def src(kind,symbol,at):
        row=c.execute('select payload,received from source where kind=? and symbol=? and cut=?',(kind,symbol,at)).fetchone()
        return (payload(row[0]),row[1]) if row else ([],0)
    def bars(sym,kind,at,step):
        raw,t=src(kind,sym,at)
        return series(raw,at,step),t
    def oi(at):
        data,t=src('oi','*',at)
        return {r['instId']:(int(r['ts']),float(r['oiCcy'])) for r in data if r.get('oiCcy')},t
    btc,bt=bars('BTC-USDT-SWAP','15m',cut,STEP)
    pool,lt=src('universe','*',cut)
    symbols={i['instId'] for i in pool if i['settleCcy']=='USDT' and i['state']=='live' and int(i['listTime'])<cut and ('asset_category' not in cfg or i.get('instCategory')==cfg['asset_category'])}
    funding,ft=src('yaobi-funding','*',cut)
    current,ot=oi(cut)
    old,pt=oi(cut-STEP)
    stats=dict(cut=cut,version=cfg['version'],symbols=len(symbols),checked=0,mismatch=0,late=0,inputs=0,after_close_oi=0)
    for s in sorted(symbols):
        b,t=bars(s,'15m',cut,STEP)
        m,mt=bars(s,'1m',cut,60000)
        d,dt=bars(s,'1Dutc',cut//DAY*DAY,DAY)
        f=common(b,m,btc)
        prev=c.execute("select stage,evidence,version from result where strategy='AH04' and symbol=? and cut=?",(s,cut-STEP)).fetchone()
        state=None
        if prev and prev[2]==cfg['AH04']['version'] and 'wave' in json.loads(prev[1]):
            state=dict(stage=prev[0],wave=json.loads(prev[1])['wave'])
        for r in c.execute('select * from result where cut=? and symbol=?',(cut,s)):
            e=json.loads(r['evidence'])
            k=r['strategy']
            stamp=r['created']
            stats['checked']+=1
            if max(t,mt,bt,ft,ot,pt,lt,dt,cut)>stamp:stats['late']+=1
            ctx=dict(f,oi_change=e['oi_change'],funding=e['funding'])
            bad=any(v!=e.get(key) for key,v in f.items()) or r['price']!=(b[-1][4] if b else None)
            if ctx['oi_change'] is not None:
                (tm,x),(tm0,y)=current[s],old[s]
                if tm>cut:stats['after_close_oi']+=1
                bad|=not (tm0<tm<=stamp and ctx['oi_change']==x/y-1 and tm==e['oi_time'] and tm0==e['prior_oi_time'])
            if ctx['funding'] is not None:
                ts,rate=funding[s]
                bad|=not (ts<=cut and rate==ctx['funding'] and ts==e['funding_time'])
            stats['inputs']+=int(bad)
            stage,why=evaluate(k,cfg[k],b,d,ctx,state)
            if (stage,why)!=(r['stage'],r['reason']):stats['mismatch']+=1
    stats['expected']=len(symbols)*sum(x.get('enabled',False) for x in cfg.values() if isinstance(x,dict))
    return stats

if __name__=='__main__':
    with contextlib.closing(connect(ro=True)) as c:
        ids=[int(i) for i in sys.argv[1:]] or [r[0] for r in c.execute("select cut from runs where status='complete' order by cut desc limit 6")]
        for cut in ids:print(json.dumps(replay(c,cut)),flush=True)
