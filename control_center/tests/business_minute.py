import sys, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from quality import *
result={}
for f,t,field in [(CORE,'feed_observations','received_at'),(YA,'snap','ts'),(ROOT/'top_bottom/state/tb.sqlite3','bars','received'),(LAB/'paper.db','signals','t')]:
 try:
  with db(f) as c:
   result[f.name]=c.execute(f'select count(*),max({field}) from {t}').fetchone()[:]
   if t=='bars':
    result['continuity']={}
    for s in ['BTCUSDT','ETHUSDT']:
     for ex in ['binance','okx']:
      for market in ['spot','perp']:
       v=c.execute('select time from bars where exchange=? and market=? and symbol=? and interval="1m" and confirmed=1 and end<=? order by time desc limit 181',(ex,market,s,ms())).fetchall()
       result['continuity'][ex+'/'+market+'/'+s]=next((i for i,x in enumerate(v) if v[0][0]-x[0]!=i*60000),len(v))
 except Exception as e:result[f.name]=type(e).__name__
print(json.dumps(result))
