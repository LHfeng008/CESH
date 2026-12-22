import errno
import journal,urllib.parse
import csv,json,time,threading,urllib.request,os,webbrowser,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from statistics import mean
ROOT=Path(__file__).resolve().parent
groups=['趋势建仓','日内波段','山寨轮动','多空组合','做市与转账','待验证']
import lab,history,opportunities
pool,codes=lab.seed()
def api(t,**kw):
    req=urllib.request.Request('https://api.hyperliquid.xyz/info',json.dumps(dict(type=t,**kw)).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=6) as f:return json.load(f)
def market():
    a,b=api('metaAndAssetCtxs')
    return {x['name']:(float(y['markPx']),float(y['openInterest']),float(y['funding'])) for x,y in zip(a['universe'],b)}
def positions(a):
    r=api('clearinghouseState',user=a)
    if abs(r['time']/1000-time.time())>90:raise ValueError('快照超时')
    return {p['coin']:[float(p['szi']),float(p['entryPx'] or 0),float(p['unrealizedPnl']),p] for p in (x['position'] for x in r['assetPositions']) if float(p['szi'])}
def change(a,b):
    if a==b:return ''
    if not b:return '平多' if a>0 else '平空'
    return ('新开' if not a else '反手' if a*b<0 else '加' if abs(b)>abs(a) else '减')+('多' if b>0 else '空')
def confirm(c,d,now):
    end=int(now//900)*900000
    k=sorted([x for x in api('candleSnapshot',req=dict(coin=c,interval='15m',startTime=end-22*900000,endTime=end-1)) if x['T']<end],key=lambda x:x['t'])[-21:]
    if [x['t'] for x in k]!=list(range(end-21*900000,end,900000)):raise ValueError()
    v=float(k[-1]['v'])/mean(float(x['v']) for x in k[:-1])
    edge=(max if d>0 else min)(float(x['h' if d>0 else 'l']) for x in k[-9:-1])
    return v,edge,(float(k[-1]['c'])-edge)*d>0
def rank(e,m,now,check=confirm):
    i,c,b,t=e['i'],e['c'],e['b'],e['t']
    if now-t>900 or c not in m:return '过期','超过15分钟或行情缺失'
    if e['op'][0] in '减平':return '退出','减仓或平仓，不推断反向开仓'
    if codes[i]>=3:return '背景','组合、做市或未验证账户仅作背景'
    if e['usd']<25000:return '观察','变化不足2.5万美元'
    px,oi,f=m[c]
    if not e['oi'] or oi<=e['oi']:return '观察','未见持仓量同步增加'
    if abs(f)>=0.0005:return '观察','小时资金费率绝对值过高'
    if abs(px/e['px']-1)>.02:return '过期','价格偏离发现价超过2%'
    d=1 if b>0 else -1
    try:v,edge,ok=check(c,d,now)
    except Exception:return '观察','收线数据不足'
    note=f'15分量比 {v:.2f}× · 前8根边界 {edge:g}'
    if not ok or v<1.5 or (px-edge)*d<=0:return '观察',note+' · 未站稳放量突破'
    return ('偏多' if d>0 else '偏空'),note+' · 回到边界内失效'
state=dict(pool=pool,groups=groups,codes=codes,rows={},events=[],ts=0,status='等待首轮同步',market={})
wake=threading.Event()
def scan():
    global state
    old=state; now=time.time();m=market();rows={};events=[];cache={}
    def check(c,d,n):
        if (c,d) not in cache:cache[c,d]=confirm(c,d,n)
        return cache[c,d]
    def read_position(row):
        try:
            return dict(p=positions(row[0]))
        except Exception as error:
            return dict(error=str(error)[:75])
    with ThreadPoolExecutor(max_workers=6) as executor:
        snapshots=list(executor.map(read_position,pool))
    for i,snapshot in enumerate(snapshots):
        if 'p' not in snapshot:
            rows[i]=snapshot
            continue
        p=snapshot['p']
        rows[i]=dict(p=p)
        if now-old['ts']>300 or 'p' not in old['rows'].get(i,{}):continue
        prev=old['rows'][i]['p']
        for c in set(p)|set(prev):
            a=prev.get(c,[0])[0];b=p.get(c,[0])[0];op=change(a,b)
            if not op or c not in m:continue
            px=m[c][0];usd=abs(b if a*b<0 else b-a)*px
            events.append(dict(i=i,c=c,a=a,b=b,op=op,usd=usd,t=now,px=px,oi=old['market'].get(c,[0,0])[1]))
    fresh=list(events)
    seen={(e['i'],e['c']) for e in events}
    events+=[dict(e) for e in old['events'] if (e['i'],e['c']) not in seen and now-e['t']<3600 and 'p' in rows[e['i']]]
    for e in events:
        e['tag'],e['reason']=rank(e,m,now,check)
    if time.time()-now>150:raise TimeoutError('本轮耗时过长')
    lab.record(pool,fresh)
    state=dict(old,rows=rows,market=m,events=events,ts=now,status='已同步' if old['ts'] and now-old['ts']<=300 else '底仓已建立')
    opportunities.capture(api,pool,fresh,old['ts'])
def loop():
    global state
    while True:
        try:scan()
        except Exception as err:state=dict(state,status='同步失败 '+str(err)[:70],events=[],ts=0,rows={},market={})
        wake.wait(90);wake.clear()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path=='/api/history':
            try:
                data=json.dumps(opportunities.history_response(pool,urllib.parse.parse_qs(query))).encode()
            except (ValueError, IndexError, KeyError):
                return self.send_error(400)
            mime='application/json'
        elif path=='/api/opportunities':
            data=json.dumps(opportunities.center(state)).encode();mime='application/json'
        elif path=='/v03.js':data=(ROOT/'v03.js').read_bytes();mime='application/javascript'
        elif self.path=='/lab':data=(ROOT/'lab.html').read_bytes();mime='text/html'
        elif self.path=='/api/lab':data=json.dumps(lab.snapshot(pool)).encode();mime='application/json'
        elif self.path=='/signals':data=(ROOT/'signals.html').read_bytes();mime='text/html'
        elif path=='/wallet':data=(ROOT/'index.html').read_bytes();mime='text/html'
        elif self.path=='/':data=(ROOT/'home.html').read_bytes();mime='text/html'
        elif self.path=='/api/whales':data=json.dumps(state).encode();mime='application/json'
        else:return self.send_error(404)
        self.send_response(200);self.send_header('Content-Type',mime+'; charset=utf-8');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_POST(self):
        host='127.0.0.1:'+str(self.server.server_port)
        if self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.headers.get('Content-Type')!='application/json' or self.path not in ['/journal','/ai','/pause','/backtest','/history-ai']:return self.send_error(403)
        try:
            n=int(self.headers['Content-Length'])
            if not 0<n<8192:return self.send_error(400)
            b=json.loads(self.rfile.read(n))
            i=int(b['i'])
            if not 0<=i<len(pool):return self.send_error(400)
            a=pool[i][0]
            if self.path=='/backtest':
                history.enqueue(a,priority=True)
                self.send_response(202);self.end_headers();return
            if self.path=='/history-ai':
                result=dict(text=opportunities.analyze(a,b))
                return self.reply(result)
            if self.path=='/pause':
                with lab.db() as c:c.execute('insert or replace into flags values(?,?)',(a,int(bool(b['pause']))))
                self.send_response(204);self.end_headers();return
            x=journal.sync(api,a,b['day'])
            result=journal.summarize(x['data'],b.get('coin',''))
            result['notes']=x['notes']
            if self.path=='/journal':result['history']=journal.history(a)
            if self.path=='/ai':result=dict(text=journal.analyze(b,result))
        except urllib.error.HTTPError as e:result=dict(error='服务响应 '+str(e.code)+'，检查模型、密钥和额度')
        except ValueError as e:result=dict(error=str(e) if str(e).startswith(('请填写','未来','所选')) else '参数或返回格式错误')
        except Exception as e:result=dict(error='请求失败 '+type(e).__name__)
        self.reply(result)
    def reply(self,result):
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.end_headers()
        self.wfile.write(json.dumps(result,default=str).encode())
    def log_message(self,*a):pass
if __name__=='__main__':
    port=os.getenv('WHALE_PORT')
    try:
        server=ThreadingHTTPServer(('127.0.0.1',int(port or '8793')),Handler)
    except OSError as error:
        if port or error.errno not in (errno.EADDRINUSE, 10048):
            raise
        server=ThreadingHTTPServer(('127.0.0.1',8794),Handler)
    lab.init()
    history.init()
    threading.Thread(target=history.worker,args=(pool,api),daemon=True).start()
    threading.Thread(target=lab.scoring,args=(pool,api),daemon=True).start()
    threading.Thread(target=lab.quotes_loop,daemon=True).start()
    threading.Thread(target=loop,daemon=True).start()
    url='http://127.0.0.1:'+str(server.server_port)
    print(url+"/",flush=True)
    if '--silent' not in sys.argv:webbrowser.open(url+"/")
    server.serve_forever()
