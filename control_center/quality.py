import contextlib,json,sqlite3,time,statistics,datetime as dt,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
T=ROOT.parent/'touzi'
LAB=ROOT/'labs/whale_v03'
CORE=ROOT/'data/cesh.sqlite3'
YA=T/'yaobi/market.db'
ZONE=dt.timezone(dt.timedelta(hours=8))
def ms():return int(time.time()*1000)
def date(v):return dt.datetime.fromtimestamp(v/1000,ZONE).strftime('%Y-%m-%d %H:%M:%S') if v else '—'
@contextlib.contextmanager
def db(f):
    with contextlib.closing(sqlite3.connect(f.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
        c.row_factory=sqlite3.Row
        c.execute('pragma query_only=on')
        c.execute('begin')
        yield c
def records(c,sql,params=()):return [dict(x) for x in c.execute(sql,params)]
def category(text):
    s=str(text).lower()
    for pat,tag in [('451','451 · 来源不可用'),('getaddrinfo','DNS 解析失败'),('dns','DNS 解析失败'),('429','429 · 限流'),('http 5','5xx · 上游异常'),('timeout','请求超时'),('timed out','请求超时'),('empty','返回空数据'),('schema','字段变化'),('keyerror','字段变化'),('stale','时间戳过期'),('locked','数据库锁定')]:
        if pat in s:return tag
    return '上游异常'
def sources():
    with db(CORE) as c:
        rows=records(c,"""select j.source,count(*) attempts,sum(a.outcome='ok') ok,max(case when outcome='ok' then received_at end)/1000 last,
           max(case when outcome!='ok' then received_at end)/1000 failed,sum(duplicates) duplicates from feed_attempts a join collection_jobs j on j.id=a.job_id
           where a.received_at>? group by j.source order by attempts desc""",((ms()-86400000)*1000,))
        for r in rows:
            if r['failed']:r['error']=category(c.execute("select detail from feed_attempts a join collection_jobs j on j.id=a.job_id where j.source=? and outcome!='ok' order by a.id desc limit 1",(r['source'],)).fetchone()[0])
        return rows
def gaps(values,start,stop,step):
    out=[];a=start
    for v in sorted(set(values)):
        if v<start or v>stop or (v-start)%step:continue
        if v>a:out.append((a,v-step,(v-a)//step))
        a=v+step
    if a<=stop:out.append((a,stop,(stop-a)//step+1))
    return out
def coverage():
    end=min(ms(),int(dt.datetime(2026,12,23,tzinfo=ZONE).timestamp()*1000))
    result=[];detail=[]
    for f in (CORE,YA):
        with db(f) as c:
            if f==CORE:
                jobs=c.execute("select id,name,source,asset,cadence_seconds,starts_at/1000,ends_at/1000 from collection_jobs where name like '%/bars'").fetchall()
            else:jobs=[(None,e+'/'+s,e,s,3600,0,None) for e,s in c.execute('select distinct ex,symbol from snap')]
            for jid,label,venue,sym,cycle,begin,until in jobs:
                step=60000 if jid else 3600000
                listed=None
                if jid:
                    listed=c.execute("""select min(cast(coalesce(json_extract(o.values_json,'$.listTime'),json_extract(o.values_json,'$.onboardDate')) as integer)) from feed_observations o join collection_jobs j on o.job_id=j.id where j.source=? and j.asset=? and o.kind='instruments'""",(venue,sym)).fetchone()[0]
                    values=[r[0] for r in c.execute("select distinct event_time/1000 from feed_observations where job_id=? and data_status!='TEST' and event_time is not null and event_time<?",(jid,end*1000))]
                else:values=[r[0]*1000 for r in c.execute("select ts from snap where ex=? and symbol=? and ts<?",(venue,sym,end//1000))]
                if not values:continue
                start=max(int(dt.datetime(2026,12,9 if jid else 7,tzinfo=ZONE).timestamp()*1000),begin or 0,listed or min(values))
                start=((start+step-1)//step)*step
                stop=min(end,until or end)//step*step-step
                if not jid:stop=min(stop,max(values))
                if start>stop:continue
                intervals=gaps(values,start,stop,step)
                note='无成交可能，待核' if venue=='GeckoTerminal' else '任务窗口缺柱' if jid else '观测间缺快照·计划待核'
                result.append(dict(db=f.name,series=label,listed=listed,first=min(values),cadence=cycle,step=step//1000,start=start,stop=stop,
                       expected=1+(stop-start)//step,missing=sum(x[2] for x in intervals),reason=note))
                for a,b,n in intervals:detail.append(dict(series=label,db=f.name,start=a,stop=b,missing=n,step=step//1000,reason=note))
    return result,detail
def duplicates(c,limit=2**62):
    return records(c,"""with x as (select id,t,sym,op,lag(t) over win as prev,lag(id) over win as old
       from signals where ref>0 and id<=? window win as (partition by a,sym,op,side,round(amount/ref,8) order by t,id))
       select old,id,sym,op,t-prev seconds,t*1000 at from x where t-prev<90 order by t""",(limit,))
SPEC={
'cesh.sqlite3':('feed_observations','received_at',.001,'按任务 5s–1h','核心 feeds','job_id,fact_key'),
'wci.sqlite3':('whale_observations','received_at',1,'按批次','Hyperliquid WCI','address,endpoint,event_key'),
'tb.sqlite3':('bars','received',1,'WS / 轮询','顶底 K 线','exchange,market,symbol,interval,time'),
'history.db':('fills','t',1,'按需','Hyperliquid 成交','a,t,id'),
'paper.db':('signals','t',1000,'事件驱动','模拟信号','id'),
'whales.sqlite':('stamps','t',1,'按需','巨鲸日志','a,d,k'),
'market.db':('snap','ts',1000,'1h','yaobi 公共快照','ex,symbol,ts')}
def allpaths():
    for b,role in [(ROOT,'正式'),(T/ROOT.name,'待归档')]:
        for n in ['data/cesh.sqlite3','data/wci.sqlite3','top_bottom/state/tb.sqlite3']:yield b/n,role
    for b,names in [(LAB,['history.db','paper.db','whales.sqlite']),(T/'CESH_Windows_Lab_v0.1',['paper.db','whales.sqlite']),(T/'CESH_Whale_Lab_V2',['whales.sqlite'])]:
        for n in names:yield b/n,'正式' if b==LAB else '旧版'
    yield YA,'正式'
def quality():
    rows=[]
    for f,role in allpaths():
        table,col,mult,plan,source,key=SPEC[f.name]
        r=dict(name=f.name,path=str(f),role=role,table=table,plan=plan,source=source,status='red',missing=None,success=None,error=None)
        rows.append(r)
        try:
            r['bytes']=f.stat().st_size
            with db(f) as c:
                n,lo,hi=c.execute(f'select count(*),min({col}),max({col}) from {table}').fetchone()
                times=[a[0] for a in c.execute(f'select distinct {col} from {table} where {col} is not null order by {col} desc limit 101')]
                lag=[(a-b)*mult/1000 for a,b in zip(times,times[1:])]
                dup=len(duplicates(c)) if table=='signals' else c.execute(f"select coalesce(sum(n-1),0) from (select count(*) n from {table} group by {key} having count(*)>1)").fetchone()[0]
                r.update(records=n,first=int(lo*mult) if lo else None,last=int(hi*mult) if hi else None,actual=round(statistics.median(lag),3) if lag else None,duplicates=dup)
                if table=='feed_observations':
                    r['success']=c.execute("select max(received_at)/1000 from feed_attempts where outcome='ok'").fetchone()[0]
                    bad=c.execute("select detail,received_at/1000 from feed_attempts where outcome!='ok' order by id desc limit 1").fetchone()
                    if bad:r['error']=date(bad[1])+' '+category(bad[0])
                elif table=='whale_observations':
                    r['success']=c.execute("select max(received_at) from whale_data_quality where status!='error'").fetchone()[0]
                    bad=c.execute("select max(received_at) from whale_data_quality where status='error'").fetchone()[0]
                    if bad:r['error']=date(bad)+' 查询失败'
                elif table=='bars':
                    r['success']=r['last']
                    r['missing']=c.execute("""with t as (select time,end,lead(time) over(partition by exchange,market,symbol,interval order by time) nx from bars where confirmed=1)
                    select coalesce(sum((nx-end)/(end-time)),0) from t where nx>end and end>time""").fetchone()[0]
                elif table=='stamps':r['success']=r['last']
                r['tables']=[a[0] for a in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
                budget={'bars':240,'snap':4500,'feed_observations':180}.get(table)
                r['status']='purple' if role!='正式' else 'yellow' if not budget or not hi or not -5000<=ms()-r['last']<=budget*1000 or r['error'] or dup or r['missing'] else 'green'
        except Exception as e:r['error']=type(e).__name__
    try:
        jobs,detail=coverage()
        for r in rows:
            if r['role']=='正式' and r['name'] in ('cesh.sqlite3','market.db'):
                group=[j for j in jobs if j['db']==r['name']]
                if group:
                    r['missing']=sum(j['missing'] for j in group)
                    if r['missing'] and r['status']=='green':r['status']='yellow'
    except Exception as e:return dict(rows=rows,error=type(e).__name__,at=ms(),jobs=[],gaps=[])
    return dict(rows=rows,jobs=jobs,gaps=detail,at=ms())
