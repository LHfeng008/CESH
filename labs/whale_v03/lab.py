import sqlite3,csv,time,datetime as dt,urllib.request,json,threading,math,re
from pathlib import Path
from contextlib import contextmanager, closing
from statistics import mean
root=Path(__file__).resolve().parent
DB=root/'paper.db'
zone=dt.timezone(dt.timedelta(hours=8))
def day(t):return dt.datetime.fromtimestamp(t,zone).date().isoformat()
@contextmanager
def db():
    with closing(sqlite3.connect(DB,timeout=15)) as c, c:
        c.row_factory=sqlite3.Row
        yield c
def init():
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists signals(id integer primary key,a text,sym text,t integer,side integer,op text,amount real,ref real);
        create table if not exists paper(id integer,delay integer,due integer,status text,entered integer,px real,closed integer,exit real,ret real,primary key(id,delay));
        create table if not exists scores(a text,d text,n integer,w real,avg real,score integer,tier text,primary key(a,d));
        create table if not exists perf(a text,d text,pnl real,dd real,ws integer,primary key(a,d));
        create table if not exists flags(a text primary key,paused integer);
        create index if not exists idx_status on paper(status,due);
        """)
def seed():
    rows=[];codes=[]
    with (root/'seed.csv').open(encoding='utf-8-sig') as f:
        for r in list(csv.reader(f))[1:]:
            a=r[1].lower().strip()
            if not re.fullmatch('0x[a-f0-9]{40}',a) or a in {x[0] for x in rows}:raise ValueError('钱包地址无效或重复 '+a)
            rows.append([a,r[3],r[4],r[2],r[0],r[5]])
            codes.append({'多空组合':3,'双向调仓':1,'其他偏多':2,'其他偏空':2,'待核实':5,'强平复盘':5,'分批退出':5}.get(r[2],0))
    return rows,codes
def record(pool,events):
    now=int(time.time())
    with db() as c:
        for e in events:
            a=pool[e['i']][0]
            i=c.execute('insert into signals(a,sym,t,side,op,amount,ref) values(?,?,?,?,?,?,?)',(a,e['c'],now,1 if e['b']>0 else -1 if e['b']<0 else 0,e['op'],e['usd'],e['px'])).lastrowid
            if e['op'].startswith(('新开','反手')) and e['usd']>=25000 and not c.execute('select 1 from flags where a=? and paused=1',(a,)).fetchone():
                for delay in (0,300,900):
                    c.execute("insert into paper(id,delay,due,status) values(?,?,?,'等待')",(i,delay,now+delay))
def settle(c,now,quotes):
    touched=set()
    for r in c.execute("select * from paper join signals using(id) where status in ('等待','持有') and due<=?",(now,)).fetchall():
        touched.add(r['a'])
        args=(r['id'],r['delay'])
        if now-r['due']>90:
            c.execute("update paper set status='缺报价' where id=? and delay=?",args);continue
        q=quotes.get(r['sym'])
        if not q:continue
        bid,ask,ts=q
        if not 0<bid<=ask or not r['due']<=ts<=now+2 or now-ts>20:continue
        d=r['side']
        if r['status']=='等待':
            px=(ask if d>0 else bid)*(1+d*.0002)
            c.execute("update paper set status='持有',entered=?,px=?,due=? where id=? and delay=?",(now,px,now+3600,*args))
        else:
            out=(bid if d>0 else ask)*(1-d*.0002)
            ratio=out/r['px']
            net=d*(ratio-1)-.0005*(1+ratio)
            c.execute("update paper set status='已结',closed=?,exit=?,ret=? where id=? and delay=?",(now,out,net,*args))
    for a in touched:decide(c,a,now)
def decide(c,a,now):
    date=day(now)
    y=list(c.execute("select ret,status from signals join paper using(id) where a=? and delay=300 and t>=? and status in ('已结','缺报价')",(a,now-90*86400)))
    z=[x[0] for x in y if x[0]!=None];n=len(z)
    w=sum(x>0 for x in z)/n if n else None
    avg=mean(z) if n else None
    perf=c.execute('select ws from perf where a=? and d=?',(a,date)).fetchone()
    score=None;tier='待验证'
    if n>=20 and perf and n>=.9*len(y):
        pf=sum(max(x,0) for x in z)/max(1e-8,sum(max(-x,0) for x in z))
        copy=40*min(1,max(0,.5+avg*100))+30*min(1,pf/2)+30*w
        score=round(.3*perf[0]+.7*copy)
        tier='观察'
        if avg>0 and score>=80:tier='优先模拟'
        if avg<=0 or score<50:tier='降级'
        dates=[day(now-i*86400) for i in range(1,7)]
        if score<50 and all(c.execute('select 1 from scores where a=? and d=? and score<50',(a,d)).fetchone() for d in dates):tier='归档'
    c.execute('insert or replace into scores values(?,?,?,?,?,?,?)',(a,date,n,w,avg,score,tier))
def performance(c,a,now,series):
    p=series['pnlHistory'];v=series['accountValueHistory']
    if len(p)<10 or p[0][0]/1000>now-28*86400 or p[-1][0]/1000<now-86400:return False
    capital=mean(float(x[1]) for x in v)
    if capital<=0:return False
    vals=[float(x[1]) for x in p];peak=vals[0];dd=0
    for x in vals:peak=max(peak,x);dd=max(dd,peak-x)
    net=vals[-1]-vals[0]
    ws=round(60*min(1,max(0,.5+net/capital))+40*max(0,1-dd/capital/.3))
    c.execute('insert or replace into perf values(?,?,?,?,?)',(a,day(now),net,dd/capital,ws))
    return True
status={'quotes':'等待信号','perf':'尚未运行'}
def quotes_loop():
    probe=0
    while True:
        try:
            with db() as c:
                if time.time()>=probe or c.execute("select 1 from paper where status in ('等待','持有') and due<=? limit 1",(time.time(),)).fetchone():
                    probe=time.time()+120
                    data={}
                    try:
                        request=urllib.request.Request(
                            'https://openapi.okx.com/api/v5/market/tickers?instType=SWAP',
                            headers={'User-Agent':'CESH-Windows-Lab/0.3','Accept':'application/json'})
                        with urllib.request.urlopen(request,timeout=6) as f:res=json.load(f)
                        for x in res['data']:
                            if x['instId'].endswith('-USDT-SWAP') and x['bidPx'] and x['askPx']:
                                data[x['instId'][:-10]]=(float(x['bidPx']),float(x['askPx']),int(x['ts'])/1000)
                        fresh=sum(0<=time.time()-q[2]<=20 for q in data.values())
                        status['quotes']=('OKX 有效报价 '+str(fresh) if fresh else 'OKX 无新鲜报价，请检查网络或系统时钟')+' · '+dt.datetime.now(zone).strftime('%H:%M:%S')
                    except Exception as err:status['quotes']='行情失败 '+str(getattr(err,'code',type(err).__name__))
                    settle(c,int(time.time()),data)
        except Exception as e:status['quotes']=type(e).__name__
        time.sleep(10)
def scoring(pool,api):
    while True:
        num=0
        for r in pool:
            try:
                now=int(time.time());a=r[0]
                with db() as c:
                    if not c.execute('select 1 from perf where a=? and d=?',(a,day(now))).fetchone():
                        try:
                            series=dict(api('portfolio',user=a))['perpMonth']
                            performance(c,a,now,series)
                        except Exception as err:status['perf']=str(type(err).__name__)
                        time.sleep(2.5)
                    decide(c,a,now)
                    num+=1
            except Exception as err:status['perf']=type(err).__name__
        status['perf']='本轮检查 '+str(num)
        time.sleep(600)
def snapshot(pool):
    with db() as c:
        current=day(time.time())
        lines=[]
        now=int(time.time())
        counts=dict(c.execute("select status,count(*) from paper where delay=300 group by status"))
        funnel=dict(c.execute("select case when op like '新开%' or op like '反手%' then case when amount>=25000 then 'eligible' else 'small' end else 'other' end,count(*) from signals group by 1"))
        funnel['orders']=sum(counts.values())
        per={r['a']:dict(r) for r in c.execute("""select a,sum(status='等待') waiting,sum(status='持有') holding,sum(status='缺报价') lost,min(case when status in ('等待','持有') then due end) next from paper join signals using(id) where delay=300 and t>=? group by a""",(now-90*86400,))}

        for i,r in enumerate(pool):
            a=r[0]
            line=dict(i=i,name=r[4],address=a,group=r[3],tier='待验证')
            for sql,params in [('select * from perf where a=? and d=?',(a,current)),('select * from scores where a=? and d=?',(a,current)),('select paused from flags where a=?',(a,))]:
                row=c.execute(sql,params).fetchone()
                if row:line.update(dict(row))
            if line.get('paused'):line['tier']='暂停'
            info=per.get(a,{})
            n=line.get('n',0);lost=info.get('lost',0)
            line.update(info)
            pending=info.get('waiting',0)+info.get('holding',0)
            line['why']=('暂停新模拟' if line.get('paused') else '缺当日业绩' if 'ws' not in line else '无5分实验' if not info else '报价覆盖不足' if n>=20 and n<.9*(n+lost) else '已评分' if line.get('score') is not None else '还差'+str(max(0,20-n))+'笔')
            lines.append(line)
        return dict(counts=counts,funnel=funnel,rows=lines,status=status,day=current,events=[dict(x) for x in c.execute('select * from signals order by id desc limit 200')],tests=[dict(x) for x in c.execute('select * from paper join signals using(id) order by id desc limit 300')],stats=[dict(x) for x in c.execute("select delay,count(ret) n,avg(ret) avg,avg(ret>0) w,sum(status='缺报价') missing from paper group by delay")])
