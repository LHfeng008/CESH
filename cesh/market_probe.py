"""One-shot public network checks, no private API, no redirects."""
import asyncio,ssl,time,json,socket,platform,urllib.request
from urllib.parse import urlsplit
from .feeds.network import PublicHTTPS,connect_host
from .feeds.catalog import catalog
from websockets.asyncio.client import connect
import websockets
def now():return int(time.time()*1000)
def route(host,r):
 try:socket.getaddrinfo(host,443);r['DNS']='OK'
 except socket.gaierror as e:r['DNS']=str(e)
 dest=connect_host(host)
 r['resolver']='system' if host==dest else 'existing DoH'
 with socket.create_connection((dest,443),6) as s:
  r['tcp']=True
  with ssl.create_default_context().wrap_socket(s,server_hostname=host) as t:r['tls']=t.version()
 return dest
def rest(name,url):
 u=urlsplit(url);r=dict(name=name,host=u.hostname,path=u.path.split('/pools/')[0].split('/pairs/')[0],at=now())
 try:
  route(u.hostname,r)
  client=PublicHTTPS(u.hostname,timeout=8,context=ssl.create_default_context())
  client.request('POST' if name=='Hyperliquid' else 'GET',u.path+('?'+u.query if u.query else ''),b'{"type":"allMids"}' if name=='Hyperliquid' else None,{'Content-Type':'application/json','User-Agent':'CESH-public-data/2'})
  res=client.getresponse();r['http']=res.status
  if res.status==200:
   d=json.load(res)
   if name.startswith('DEX'):r['pairs']=len(d.get('pairs') or [])
   elif name.startswith('OKX'):r['count']=len(d['data']);r['event']=int(d['data'][0][0])
   elif name.startswith('Binance'):r['event']=d[0][0]
   elif name=='Hyperliquid':r['markets']=len(d)
   else:r['data']=bool(d.get('data'))
   r['received']=now()
  client.close()
 except Exception as e:r['error']=str(e)[:110]
 return r
async def ws(name,host,path):
 r=dict(name=name,host=host,path=path,at=now())
 try:
  dest=await asyncio.to_thread(route,host,r)
  async with connect('wss://'+host+path,host=dest,port=443,open_timeout=8,close_timeout=1) as w:
   r['http']=101
   if name.startswith('OKX'):
    await w.send(json.dumps(dict(op='subscribe',args=[dict(channel='candle1m',instId='BTC-USDT'+('-SWAP' if 'Swap' in name else ''))])))
   async with asyncio.timeout(16):
    while r.get('valid',0)<2:
     d=json.loads(await w.recv())
     if d.get('event')=='subscribe':r['ack']=True;continue
     if 'event' in d:raise ValueError(d['event'])
     k=d['data'][0] if name.startswith('OKX') else d['data']['k']
     if float(k[4] if isinstance(k,list) else k['c'])>0:
      r.setdefault('first',now());r.update(last=now(),event=int(k[0] if isinstance(k,list) else k['t']),valid=r.get('valid',0)+1)
    await (await w.ping());r['pong']=True
 except Exception as e:r['error']=type(e).__name__+' '+str(e)[:95]
 return r
async def main():
 urls={'BinanceSpot':'https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1m&limit=1','BinanceUSD':'https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1m&limit=1','Hyperliquid':'https://api.hyperliquid.xyz/info'}
 for k,s in [('Spot',''),('Swap','-SWAP')]:urls['OKX'+k]='https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT'+s+'&bar=1m&limit=1'
 for f in catalog():
  if f.source=='DEXScreener' or f.source=='GeckoTerminal' and f.market=='ethereum' and f.kind=='bars':urls[f.source+f.market]=f.url
 rows=await asyncio.gather(*(asyncio.to_thread(rest,k,v) for k,v in urls.items()),ws('BinanceSpotWS','data-stream.binance.vision','/stream?streams=btcusdt@kline_1m'),ws('BinanceUSDWS','fstream.binance.com','/market/stream?streams=btcusdt@kline_1m'),*(ws('OKX'+s+'WS','ws.okx.com','/ws/v5/business') for s in ['Spot','Swap']))
 print(json.dumps(dict(python=platform.python_version(),ws=websockets.__version__,proxy=list(urllib.request.getproxies()),rows=rows)))
if __name__=='__main__':asyncio.run(main())
