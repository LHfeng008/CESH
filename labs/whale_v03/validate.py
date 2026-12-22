import lab,radar,tempfile,time,threading,json,urllib.request as req
from pathlib import Path
from unittest.mock import patch
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    lab.DB=Path(tmp)/'test.db'
    lab.init();lab.init()
    p=radar.pool;a=p[0][0];now=int(time.time())-5000
    with patch('time.time',return_value=now):
        lab.record(p,[dict(i=0,c='BTC',b=-1,op='新开空',usd=30000,px=100)])
    with lab.db() as c:
        for t in [now,now+300,now+900]:lab.settle(c,t,{'BTC':(100,101,t)})
        lab.settle(c,now+3600,{'BTC':(88,89,now+3600)})
        lab.settle(c,now+4700,{})
        assert c.execute('select count(*) from paper where ret>0').fetchone()[0]==1
        assert c.execute("select count(*) from paper where status='缺报价'").fetchone()[0]==2
        lab.decide(c,a,now+5000)
        assert c.execute('select tier from scores').fetchone()[0]=='待验证'
        t0=now-30*86400
        c.execute('delete from paper')
        for j in range(25):
            ix=c.execute("insert into signals(a,t) values(?,?)",(a,t0)).lastrowid
            c.execute("insert into paper(id,delay,status,ret) values(?,300,'已结',-0.01)",(ix,))
        for k in range(7):
            t=now-(6-k)*86400
            assert lab.performance(c,a,t,dict(pnlHistory=[[(t-j*86400)*1000,j] for j in range(30,-1,-1)],accountValueHistory=[[0,100]]))
            lab.decide(c,a,t)
        assert c.execute('select tier from scores where d=?',(lab.day(now),)).fetchone()[0]=='归档'
    srv=radar.ThreadingHTTPServer(('127.0.0.1',0),radar.Handler)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(srv.server_port)
    for path in ['/','/lab','/signals','/api/whales','/api/lab']:assert req.urlopen(url+path).status==200
    for flag in (True,False):
        assert req.urlopen(req.Request(url+'/pause',json.dumps(dict(i=0,pause=flag)).encode(),{'Origin':url,'Content-Type':'application/json'})).status==204
        assert lab.snapshot(p)['rows'][0]['paused']==flag
    srv.shutdown();srv.server_close()
    print('PASS')
