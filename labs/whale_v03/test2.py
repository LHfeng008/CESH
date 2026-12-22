import tempfile,lab,time
from pathlib import Path
from unittest.mock import patch
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
 lab.DB=Path(d)/'test.db'
 lab.init();pool,_=lab.seed();a=pool[0][0];t=int(time.time())-3900
 with patch('time.time',return_value=t):
  lab.record(pool,[dict(i=0,c='BTC',b=1,op='新开多',usd=30000,px=100)])
 with lab.db() as c:
  lab.settle(c,t+300,{'BTC':(99,100,t+300)})
  lab.settle(c,t+3900,{'BTC':(105,106,t+3900)})
  x=c.execute('select * from scores').fetchone()
  assert x['n']==1 and x['w']==1 and x['avg']>0 and x['score']==None
  c.execute('insert or replace into perf values(?,?,?,?,?)',(a,lab.day(t+3900),100,0,90))
  for j in range(19):
   k=c.execute("insert into signals(a,t) values(?,?)",(a,t)).lastrowid
   c.execute("insert into paper(id,delay,status,ret) values(?,300,'已结',0.01)",(k,))
  lab.decide(c,a,t+3900)
 y=lab.snapshot(pool)
 assert y['counts']['已结']==20 and y['rows'][0]['score']!=None
 print('1 and 20 OK')
