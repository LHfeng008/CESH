"""Isolated research fixtures. No connector, live store or order path."""
import json,contextlib
import pytest
from cesh.alpha import universe as u, signal_store as st, versions as vs, scheduler as sch
from cesh.alpha.features import series,group5
from cesh.alpha.signal_engine import evaluate
from unittest.mock import Mock
T=u.STEP

@pytest.fixture
def env(tmp_path,monkeypatch):
    path=tmp_path/'lab.sqlite'
    conf=tmp_path/'settings.json'
    conf.write_bytes(st.CONFIG.read_bytes())
    monkeypatch.setattr(u,'DIR',tmp_path)
    connect=u.connect
    for mod in (st,u,vs,sch):
        monkeypatch.setattr(mod,'connect',lambda ro=False:connect(path,ro))
        if hasattr(mod,'CONFIG'):monkeypatch.setattr(mod,'CONFIG',conf)
    u.init()
    with contextlib.closing(u.connect()) as c:
        with c:cfg=st.settings(c)
        yield c,cfg

def bar(t,p=100,v=100):
    return (t*T,p,p+1,p-1,p,v,1)
def test_wave(env):
    _,cfg=env
    bars=[bar(i) for i in range(32)]
    prev=None
    for p,v,expected in [(117,300,'FIRST_WAVE'),(111,110,'PULLBACK')]+[(111,80,'PULLBACK')]*3+[(111,80,'CONSOLIDATION'),(114,130,'BREAKOUT'),(115,80,'CONFIRMED')]:
        f=dict(change=.01,ratio15=2,oi_change=.01,funding=.0001)
        bars.append(bar(len(bars),p,v))
        stage,_=evaluate('AH04',cfg['AH04'],bars,[],f,prev)
        assert stage==expected
        prev=dict(stage=stage,wave=f['wave'])

def test_rejection(env):
    _,cfg=env
    b=[bar(i) for i in range(33)]
    f=dict(change=0,ratio15=1,oi_change=.01,funding=0)
    assert evaluate('AH04',cfg['AH04'],b,[],f)[0]=='EXPIRED'
    assert evaluate('AH01',cfg['AH01'],[],[],{})[0]=='DATA_BLOCKED'
    assert '资金费率' in evaluate('AH03',cfg['AH03'],b,[],dict(f,funding=None))[1]
    assert evaluate('AH04',cfg['AH04'],b+[bar(33,120)],[],dict(f,oi_change=-.01))[0]=='FAILED'

def test_clock(env,monkeypatch):
    _,cfg=env
    monkeypatch.setattr(sch,'now',lambda:10*T+20000)
    def context(t):
        return sch.get_context('X',10*T,cfg,{'X':[t,3]},{'X':[9*T+5000,2]}, {})
    assert context(10*T)['oi_change']==.5
    for t in (8*T,10*T+21000):assert context(t)['oi_change'] is None
    assert context(10*T)['funding'] is None
    with pytest.raises(ValueError):sch.batch(11*T)

def test_compression():
    for k in ('1m','15m','1Dutc','oi'):
        assert u.payload(u.pack(k,[[123,'1']]))==[[123,'1']]
        assert u.payload('[[123,"1"]]')==[[123,'1']]

def test_universe(env,monkeypatch):
    instruments=[dict(instId=k,instCategory=k,listTime='1',settleCcy='USDT',state='live') for k in ('1','3','4','')]
    monkeypatch.setattr(u,'source',lambda *a:(1,instruments))
    assert u.instruments(T)=={'1':1}
    assert len(u.instruments(T,None))==4

def test_replay():
    data=[[i*60000,10,11,9,10,1,2,3,'1'] for i in range(12)]
    reference=series(data[:10],600000,60000)
    data[10][-1]='0'
    data[11][2]=9999
    assert series(data[::-1],600000,60000)==reference
    assert not series(data,660000,60000)
    assert len(group5(reference))==2
    with pytest.raises(ValueError):series(data+[[0,10,12,9,10,1,2,3,'1']],600000,60000)

def test_lock(env):
    with u.lock('scanner'),pytest.raises(SystemExit):
        with u.lock('scanner'):pass

def test_idempotence_and_maturity(env):
    c,cfg=env
    for i in range(2):
        st.save(c,T,'X','AH02',cfg['AH02'],'EARLY','test',{},100,T+2)
    assert c.execute('select count(*) from result').fetchone()[0]==1
    assert c.execute('select count(*) from lifecycle').fetchone()[0]==1
    st.track(c,'X',2*T,[bar(2)])
    assert not c.execute('select * from outcomes').fetchall()
    for i in range(2):st.track(c,'X',3*T,[bar(2,102),bar(3,500)])
    row,=c.execute('select * from outcomes').fetchall()
    assert row['horizon']==15
    assert json.loads(row['outcome'])['mfe']==pytest.approx(.03)

def test_retry(env,monkeypatch):
    h=Mock()
    h.request.side_effect=[TimeoutError,None]
    h.getresponse.return_value.status=200
    h.getresponse.return_value.read.return_value=b'{"code":"0","data":[1]}'
    monkeypatch.setattr(u,'PublicHTTPS',lambda *a,**kw:h)
    monkeypatch.setattr(u.time,'sleep',lambda _:None)
    assert u.source('15m','X',T,lambda:u.public('fixture'))[1]==[1]
    assert u.source('15m','X',T,lambda:1/0)[1]==[1]
    assert h.request.call_count==2

def test_version(env):
    c,cfg=env
    old=cfg['AH04']['version']
    assert vs.update('AH04',values={'wave':.16})!=old
    assert vs.update('AH04',version=old)==old
    with pytest.raises(ValueError):vs.update('AH04',values={'breakout':1.1})
    st.toggle('AH04',False)
    assert not st.settings(c)['AH04']['enabled']
    assert st.settings(c)['AH01']['enabled']
    with pytest.raises(ValueError):st.toggle('AH01',1)

def test_resume(env):
    c,cfg=env
    with c:c.execute("insert into runs values(?,?,?,?,?,?,?,?)",(T,T,T,T,1,'complete',json.dumps(cfg),None))
    sch.batch(T)
    assert c.execute('select count(*) from runs').fetchone()[0]==1
