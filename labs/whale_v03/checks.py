import journal as j, tempfile, pathlib, json, radar, time, unittest.mock as mock
d='2026-12-10';t,e=j.window(d)
assert e-t==86399999 and time.gmtime(t/1000).tm_hour==16
f=dict(time=t,coin='ZEC',dir='Open Long',px='100',sz='3',side='B',startPosition='0',closedPnl='0',fee='0.1',oid=1,tid=1)
g=dict(f,time=t+12,dir='Close Long',side='A',startPosition='3',px='110',closedPnl='30',tid=2)
def api(k,**kw):
 if k=='userFunding':return [dict(time=t+1,delta=dict(coin='ZEC',usdc='-0.3'))]
 return [f,g,g,dict(f,time=t-1),dict(f,time=e+1)] if kw['startTime']==t else [g]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
 j.DB=pathlib.Path(tmp)/'x'
 x=j.sync(api,'w',d)
 y=j.summarize(x['data'])
 assert len(x['data'])==3 and y['stats']['ZEC']['net']==j.N('29.5')
 assert y['trades'][1][6]=='0' and not j.summarize(x['data'],'MON')['stats']
 assert len(j.sync(None,'w',d)['data'])==3
 assert j.sync(None,'z',d)['notes'][0][2]
 y['notes']=x['notes']
 with mock.patch('urllib.request.build_opener') as op:
  op.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"choices":[{"message":{"content":"ok"}}]}'
  assert j.analyze(dict(model='test',key='fake-test-key',provider='OpenAI',day=d),y)=='ok'
  req=op.return_value.open.call_args.args[0]
  assert b'fake-test-key' not in req.data and req.get_header('Authorization')=='Bearer fake-test-key'
 assert j.history("w")[0][6]==j.N("29.5")
 assert len(radar.pool)==82
 print('OK')
