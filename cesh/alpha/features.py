"""UTC windows. Bar tuple = open timestamp, O,H,L,C,quote turnover,base volume."""
import math,statistics as st
from .universe import STEP
def series(raw,cut,step):
 out={}
 for r in raw:
  t=int(r[0])
  if t+step>cut or str(r[8])!='1':continue
  o,h,l,c,v,b=map(float,[*r[1:5],r[7],r[6]])
  if t%step or not all(math.isfinite(x) for x in [o,h,l,c,v,b]) or not (0<l<=min(o,c)<=max(o,c)<=h and v>=0 and b>=0):raise ValueError('invalid candle')
  if t in out and out[t]!=(t,o,h,l,c,v,b):raise ValueError('conflicting bars')
  out[t]=(t,o,h,l,c,v,b)
 rows=[];t=cut-step
 while t in out:
  rows.append(out[t]);t-=step
 return rows[::-1]
def group5(b):
 seq=[]
 for j in range(len(b)-5,-1,-5):
  x=b[j:j+5]
  if x[0][0]%300000:break
  seq.append((x[0][0],x[0][1],max(y[2] for y in x),min(y[3] for y in x),x[-1][4],sum(y[5] for y in x),sum(y[6] for y in x)))
 return seq[::-1]
def div(a,b):return a/b if b else None
def ratio(b):
 return div(b[-1][5],st.mean(x[5] for x in b[-21:-1])) if len(b)>=21 else None
def daily_features(d,price):
 def tr(i):
  _,o,h,l,c,*_=d[i]
  return max(h-l,abs(h-d[i-1][4]),abs(l-d[i-1][4]))
 def span(n):return max(x[2] for x in d[-n:])/min(x[3] for x in d[-n:])-1
 def rank(n):return sum(x[4]<=d[-1][4] for x in d[-n:])/n
 closes=[x[4] for x in d];chg=[math.log(a/b) for a,b in zip(closes[1:],closes)]
 return dict(rank30=rank(30),rank90=rank(90),drawdown=price/max(x[2] for x in d)-1,range7=span(7),range14=span(14),
  atr_contraction=div(st.mean(tr(i) for i in range(-7,0)),st.mean(tr(i) for i in range(-21,-7))),
  volatility=div(st.pstdev(chg[-7:]),st.pstdev(chg[-21:-7])),bandwidth=4*st.pstdev(closes[-20:])/st.mean(closes[-20:]),
  vol7=div(sum(x[5] for x in d[-7:]),sum(x[5] for x in d[-14:-7])),resistance=max(x[2] for x in d[-14:])/price-1,
  volume_divergence=closes[-1]<closes[-8] and sum(x[5] for x in d[-7:])>sum(x[5] for x in d[-14:-7]),float_cap=None,float_ratio=None,low_buy=None)
def common(b,m,btc):
 if len(b)<21:return {}
 x=b[-1];prev=b[-2];chg=x[4]/prev[4]-1
 return dict(change=chg,turnover=x[5],ratio15=ratio(b),ratio1=ratio(m),ratio5=ratio(group5(m)),acceleration=chg-(prev[4]/b[-3][4]-1),
  relative_btc=chg-(btc[-1][4]/btc[-2][4]-1) if len(btc)>=2 else None,
  high20=max(r[2] for r in b[-21:-1]),upper_wick=div(x[2]-max(x[1],x[4]),x[2]-x[3]),
  illiquidity=div(abs(chg),x[5]),hold_previous=prev[4]>max(r[2] for r in b[-21:-2]) and x[4]>=prev[4],
  active_buy_ratio=None,trade_count_change=None,cvd=None,liquidation=None,whale_direction=None,spot_spread=None,kol=None)
