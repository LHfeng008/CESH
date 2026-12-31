"""Offline audit: no exchange requests or writes to production storage."""
import sys,csv,itertools,math
from quality import *
from repair_queue import TB,DIR
def audit(out):
 universe=json.loads((DIR/'universe.json').read_text()) if (DIR/'universe.json').exists() else {}
 results=[];holes=[]
 def series(filename,label,step,seq,lower=0,upper=None,offset=0,listing=None):
  counts=collections.Counter();times=set();valid=set();first=last=None
  for t,o,h,l,p,v,closed in seq:
   if not t or t<1483228800000 or t>ms()+5000 or (t-offset)%step:
    counts['time']+=1;continue
   if t<lower or (upper and t>upper):continue
   if t in times:counts['duplicates']+=1
   times.add(t)
   try:o,h,l,p=map(float,[o,h,l,p])
   except (ValueError,TypeError):counts['price']+=1;continue
   try:v=float(v)
   except (ValueError,TypeError):counts['volume']+=1;continue
   if not all(isinstance(x,(float,int)) and math.isfinite(x) and x>0 for x in [o,h,l,p]) or not l<=min(o,p)<=max(o,p)<=h:counts['price']+=1;continue
   if not isinstance(v,(float,int)) or not math.isfinite(v) or v<0:counts['volume']+=1;continue
   if str(closed) in ('False','0') or (filename!='market.db' and t+step>ms()):counts['unclosed']+=1;continue
   if closed is None:counts['unknown_close']+=1
   valid.add(t)
  if times:
   x=max(lower or min(times),listing or min(times));x=((x-offset+step-1)//step)*step+offset
   y=min(upper or max(times),((ms()-offset)//step)*step+offset-step)
   if filename=='market.db':y=max(times)
   expected=max(0,(y-x)//step+1)
   missing=gaps(valid,x,y,step) if x<=y else []
   for a,b,n in missing:holes.append(dict(db=filename,series=label,begin=date(a),end=date(b),step=step//1000,missing=n))
   first=min(valid,default=None);last=max(valid,default=None)
   n=sum(v for _,_,v in missing)
  else:expected=n=None
  results.append(dict(db=filename,series=label,step=step//1000,listing=date(listing),earliest=date(first),latest=date(last),expected=expected,valid=expected-n if n!=None else None,missing=n,duplicates=counts['duplicates'],bad_price=counts['price'],bad_volume=counts['volume'],bad_time=counts['time'],open_or_unconfirmed=counts['unclosed'],unknown_close=counts['unknown_close']))
 with db(CORE) as c:
  for jid,name,begin,end,venue,sym in c.execute("select id,name,starts_at/1000,ends_at/1000,source,asset from collection_jobs where name like '%/bars'"):
   ls=c.execute("""select min(cast(coalesce(json_extract(o.values_json,'$.listTime'),json_extract(o.values_json,'$.onboardDate')) as integer)) from feed_observations o join collection_jobs j on o.job_id=j.id where j.source=? and j.asset=? and o.kind='instruments'""",(venue,sym)).fetchone()[0]
   rows=c.execute("select event_time/1000,values_json from feed_observations where data_status!='TEST' and job_id=?",(jid,))
   series(CORE.name,name,60000,((t,*[v.get(k) for k in ['open','high','low','close','volume','confirmed']]) for t,raw in rows for v in [json.loads(raw)]),max(begin or 0,int(dt.datetime(2026,12,9,tzinfo=ZONE).timestamp()*1000)),(end or ms())//60000*60000-60000,listing=ls)
 with db(YA) as c:
  for ex,s in c.execute('select distinct ex,symbol from snap'):
   seq=c.execute('select ts*1000,price,price,price,price,vol_1h,1 from snap where ex=? and symbol=?',(ex,s))
   series(YA.name,ex+'/'+s,3600000,seq,int(dt.datetime(2026,12,7,tzinfo=ZONE).timestamp()*1000),listing=universe.get(s) if ex=='okx' else None)
 with db(TB) as c:
  for ex,m,s,i in c.execute('select distinct exchange,market,symbol,interval from bars'):
   step={'1m':60,'5m':300,'15m':900,'30m':1800,'1h':3600,'4h':14400,'1d':86400,'1w':604800}[i]*1000
   seq=c.execute('select time,open,high,low,close,volume,confirmed from bars where exchange=? and market=? and symbol=? and interval=?',(ex,m,s,i))
   series(TB.name,'/'.join([ex,m,s,i]),step,seq,offset=345600000 if i=='1w' else 0)
 with db(LAB/'history.db') as c:
  query="""select json_extract(body,'$.coin'),min(t),max(t),count(*),count(*)-count(distinct a||':'||id),
   sum(coalesce(cast(json_extract(body,'$.px') as real),0)<=0),sum(coalesce(cast(json_extract(body,'$.sz') as real),0)<=0),sum(t<1483228800000 or t>? or t!=json_extract(body,'$.time')) from fills group by 1"""
  for s,lo,hi,n,dup,p,v,t in c.execute(query,(ms(),)):
   results.append(dict(db='history.db',series='Hyperliquid/'+str(s),earliest=date(lo),latest=date(hi),records=n,duplicates=dup,bad_price=p,bad_volume=v,bad_time=t))
 for n,data in [('Series',results),('Intervals',holes)]:
  with (out/('CESH-2C-'+n+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,list(dict.fromkeys(k for r in data for k in r)));w.writeheader();w.writerows(data)
 print(len(results),len(holes))
if __name__=='__main__':audit(Path(sys.argv[1]))
