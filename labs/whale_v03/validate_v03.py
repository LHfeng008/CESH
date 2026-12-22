"""Regression tests. Fixtures are written only to temporary databases."""
import json
from pathlib import Path
import tempfile
import threading
import urllib.request
from unittest.mock import patch

import history as h
import lab
import opportunities as o
import radar

M = h.MINUTE
t = 300*h.HOUR
address = radar.pool[0][0]
fills = [
    dict(coin='BTC', time=t+1, tid=1, startPosition='0', sz='2', side='B', dir='Open Long', px='100'),
    dict(coin='BTC', time=t+M, tid=2, startPosition='2', sz='1', side='B', dir='Open Long', px='101'),
    dict(coin='BTC', time=t+70*M, tid=3, startPosition='3', sz='5', side='A', dir='Long > Short', px='110'),
    dict(coin='BTC', time=t+100*M, tid=4, startPosition='-2', sz='2', side='B', dir='Close Short', px='105'),
]
events, excluded = h.transitions(fills)
assert not excluded and len(events)==2 and events[0]['exit']==fills[2]['time']
assert events[1]['side']==-1 and events[1]['exit']==fills[3]['time']
prices = {k:[100+(k-t)/M/10]*4 for k in range(t,t+1500*M,M)}
funding = {hour:(hour,.0001) for hour in range(t,t+26*h.HOUR,h.HOUR)}
long = h.replay(events[0],5,60,t+100*M,prices,funding,[])
assert long['entry']==t+6*M and long['out']==t+66*M and long['net']>0
assert long['fee']>0 and long['slip']>0 and long['funding']>0
short = h.replay(events[1],1,15,t+100*M,prices,funding,[])
assert short['net']<0 and short['slip']>0
follow = h.replay(events[0],5,0,t+100*M,prices,funding,[])
assert follow['out']==t+70*M
assert h.replay(events[1],30,0,t+150*M,prices,funding,[])=='入场前巨鲸已退出'
assert '资金费' in h.replay(events[0],5,60,t+100*M,prices,{},[])
assert 'K线' in h.replay(events[0],5,60,t+100*M,{},funding,[])
assert h.replay(events[0],5,1440,t+100*M,prices,funding,[])=='回测窗口内尚未到可结算时间'
stats = h.statistics([long, short],{})
assert stats['n']==2 and stats['win']==.5 and stats['dd']>0 and stats['score'] is not None and not stats['eligible']
enough = dict(h.statistics([long,short]*20,{}),avg=.01,payoff=2)
event = dict(events[0], detected=t/1000)
assert o.classify(event,100,0,enough,t/1000+60)['tag']=='等待入场确认'
assert o.classify(event,100,0,enough,t/1000+370)['tag']=='已通过跟单验证'
assert o.classify(event,100,.001,enough,t/1000+370)['tag']=='风险过高'
assert o.classify(event,None,0,enough,t/1000+370)['tag']=='数据不足'


class FixtureMarket:
    def load(self, coin):
        return prices,funding,[]


with tempfile.TemporaryDirectory() as tmp, patch('history.time.sleep'):
    h.DB = Path(tmp)/'history.db'
    lab.DB = Path(tmp)/'paper.db'
    h.init()
    h.init()
    lab.init()
    report = h.run(lambda *a, **kw: fills+fills,address,t+1500*M,FixtureMarket())
    assert len(report['results'])==20 and report['fills']==4 and report['events']==2
    assert h.run(lambda *a, **kw: [],address,t+1500*M,FixtureMarket())['fills']==4
    with h.db() as c:
        c.executemany('INSERT INTO candles VALUES(?,?,?)',(('BTC',k,json.dumps(v)) for k,v in prices.items()))
    lab.init()
    server = radar.ThreadingHTTPServer(('127.0.0.1',0),radar.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}'
    try:
        def get(path):
            with urllib.request.urlopen(url+path) as response:
                return response.read()
        for page in ['/','/wallet?i=0&section=journal','/v03.js','/lab','/signals']:
            assert get(page)
        assert len(json.loads(get('/api/history')))==82
        assert json.loads(get('/api/history?i=0'))['results'][h.DEFAULT]['n']==2
        assert json.loads(get('/api/history?i=0&chart=0'))['bars']
        assert not json.loads(get('/api/opportunities'))
        with urllib.request.urlopen(urllib.request.Request(url+'/backtest',b'{"i":0}',
                {'Content-Type':'application/json','Origin':url})) as response:
            assert response.status==202
        assert h.pending.popitem()[0]==address
    finally:
        server.shutdown()
        server.server_close()
print('V0.3 PASS')
