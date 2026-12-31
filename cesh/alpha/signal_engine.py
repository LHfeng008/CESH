"""Research classifications. None of these decisions routes an order."""
from .features import daily_features,div
from statistics import mean

def ah01(b,d,f,p,previous):
 if len(d)<90:return 'DATA_BLOCKED','已收线日线不足 90 根'
 f.update(daily_features(d,b[-1][4]))
 if f['relative_btc'] is None:return 'DATA_BLOCKED','BTC 基准缺失'
 if abs(f['funding'])>=p['funding_cap']:return 'FAILED','费率拥挤'
 if f['rank30']>p['low_rank'] or f['rank90']>p['low_rank']:return 'EXPIRED','不在双低位分位'
 if f['range7']>p['range7'] or not f['atr_contraction'] or f['atr_contraction']>=1:return 'WATCH','低位但未收缩'
 if f['oi_change']<p['oi_growth'] or not f['vol7'] or f['vol7']<p['vol_ratio']:return 'WATCH','量能或持仓增量不足'
 if f['resistance']>=0 or f['relative_btc']<=0:return 'BUILDING','等待突破阻力及相对强度'
 return 'CONFIRMED','低分位、收缩、量仓增长、相对强且突破'
def ah02(b,d,f,p,previous):
 if f['ratio1'] is None or f['ratio5'] is None:return 'DATA_BLOCKED','分钟量比不可用'
 if f['change']>=p['max_gain']:return 'OVERHEATED','过度拉升'
 if f['turnover']<p['min_turnover'] or (f['upper_wick'] or 0)>p['max_wick']:return 'RISK','流动性或上影风险'
 if b[-1][2]>f['high20']>=b[-1][4]:return 'FAILED','冲高未站稳'
 if f['ratio15']<p['ratio'] or max(f['ratio1'],f['ratio5'])<p['fast_ratio']:return 'EXPIRED','多周期量比未达标'
 if f['oi_change']<=0 or f['acceleration']<=0:return 'WATCH','异动但 OI 或加速度不支持'
 if b[-1][4]<=f['high20'] or not f['hold_previous']:return 'EARLY','早期异动，等待突破后承接'
 return 'CONFIRMED','多周期放量并连续站稳，持仓量增加'
def ah03(b,d,f,p,previous):
 trend='横盘' if abs(f['change'])<=p['flat'] else '上涨' if f['change']>0 else '下跌'
 oi='增加' if f['oi_change']>0 else '减少' if f['oi_change']<0 else '不变'
 f['observed']=trend+' / OI '+oi
 f['inference']='无法仅凭持仓量确定资金方向'
 if abs(f['funding'])>=p['funding_cap']:return 'RISK',f['observed']+'，费率异常'
 if f['oi_change']<p['min_growth'] or f['ratio15']<p['volume_ratio']:return 'EXPIRED',f['observed']+'，量仓门槛未达'
 if trend=='横盘':return 'BUILDING','横盘放量增仓，方向待判'
 return 'CONFIRMED',f['observed']+'，相对放量，仅作观测'
def ah04(b,d,f,p,previous):
 x=b[-1];price=x[4]
 if previous and previous['stage'] in ('FIRST_WAVE','PULLBACK','CONSOLIDATION','BREAKOUT'):
  w=dict(previous['wave']);f['wave']=w
  w['age']+=1
  if w['age']>p['max_age']:return 'EXPIRED','超过结构窗口'
  if x[3]<w['support']:return 'FAILED','支撑破坏'
  if f['change']>0 and f['oi_change']<0:return 'FAILED','涨价减仓否决'
  if previous['stage']=='BREAKOUT':
   if x[4]<=w['ceiling'] or f['oi_change']<0 or abs(f['funding'])>=p['funding_cap']:return 'FAILED','未守住突破上沿或资金条件恶化'
   w['held']+=1
   if w['held']>=p['hold_bars']:return 'CONFIRMED','收线确认承接'
   return 'BREAKOUT','继续观察承接'
  if previous['stage']=='FIRST_WAVE':
   if price>w['peak']:return 'FAILED','未回落直接延伸，一波流否决'
   if 1-price/w['peak']<p['pullback_min']:return 'FIRST_WAVE','等待明确回落'
   w['box']=[];return 'PULLBACK','回落守住支撑'
  box=w['box'];n=len(box)
  if n:
   top=max(i[0] for i in box);floor=min(i[1] for i in box);base=mean(i[2] for i in box)
   if price>top and n>=p['min_box']:
    f['break_ratio']=div(x[5],base)
    if top/floor-1>p['box_range'] or base>w['volume']*p['volume_contraction']:return 'FAILED','未形成缩量横盘'
    if not base or x[5]<base*p['breakout']:return 'FAILED','突破量比不足'
    if f['oi_change']<=0 or abs(f['funding'])>=p['funding_cap']:return 'FAILED','突破缺少同步增仓或费率过热'
    w.update(ceiling=top,held=0);return 'BREAKOUT','突破等待下一根已收线承接'
   if n>=p['max_box']:return 'EXPIRED','横盘超过上限'
  box.append([x[2],x[3],x[5]])
  if max(i[0] for i in box)/min(i[1] for i in box)-1>p['box_range']:return 'FAILED','盘整振幅超限'
  return ('CONSOLIDATION','横盘等待放量突破') if len(box)>=p['min_box'] else ('PULLBACK','横盘根数不足')
 start=min(v[3] for v in b[-p['wave_window']-1:-1])
 if price/start-1<p['wave'] or price<max(v[4] for v in b[-p['wave_window']:-1]):return 'EXPIRED','未出现一波收线新高'
 if f['oi_change']<0:return 'FAILED','涨价减仓否决'
 f['wave']=dict(start=start,peak=price,support=price-(price-start)*p['max_retrace'],age=0,volume=x[5])
 return 'FIRST_WAVE','首波达到门槛，等待回落'
def ah05(b,d,f,p,previous):
 hist=b[-p['window']-1:-1]
 low=min(hist,key=lambda v:v[3]);peak=max((v for v in hist if v[0]>=low[0]),key=lambda v:v[2])
 gain=peak[2]/low[3]-1;retr=div(peak[2]-b[-1][4],peak[2]-low[3])
 f.update(first_start=low[0],first_peak=peak[0],wave_gain=gain,retrace=retr,
          consolidation=None,second_wave=None,pre_move={})
 for h in (1,4,24,72,168):
  prior=[r for r in b if r[0]<low[0]]
  f['pre_move'][str(h)]=prior[-1][4]/prior[-4*h][1]-1 if len(prior)>=4*h else None
 # Daily context stops at the UTC midnight preceding the low.
 end=low[0]//86400000*86400000
 days=[r for r in d if r[0]<end]
 f['daily_context_end']=end
 for n in (3,7):
  if f['pre_move'][str(n*24)] is None and len(days)>=n and days[-1][0]+86400000==end:
   f['pre_move'][str(n*24)]=days[-1][4]/days[-n][1]-1
 f['pre_turnover']=prior[-1][5] if prior else None
 f['wave_volume_ratio']=div(peak[5],low[5])
 f['breakout_pattern']=None
 if low[0]==peak[0] and gain>=p['wave']:
  return 'DATA_BLOCKED','同柱高低点次序未知'
 if gain<=p['control']:return 'CONTROL','窗口无大幅拉升，对照观察'
 if gain<p['wave']:return 'EXPIRED','窗口涨幅未达案例门槛'
 if retr is not None and retr>p['max_retrace']:return 'FAILED','首波回撤超过上限，失败样本'
 return 'WATCH','已观察到波动结构，未经历史验证'
STRATEGIES={'AH01':ah01,'AH02':ah02,'AH03':ah03,'AH04':ah04,'AH05':ah05}
def evaluate(key,spec,b,d,f,previous=None):
 if len(b)<21 or (key!='AH01' and len(b)<spec['minimum_history']):return 'DATA_BLOCKED','连续已收线历史不足'
 if f.get('ratio15') is None:return 'DATA_BLOCKED','历史成交额缺失或为零'
 for field in spec['required_inputs']:
  if field=='OI' and f.get('oi_change') is None:return 'DATA_BLOCKED','OI 缺失或过期'
  if field=='funding' and f.get('funding') is None:return 'DATA_BLOCKED','资金费率缺失或过期'
  if field=='daily' and key=='AH05' and len(d)<7:return 'DATA_BLOCKED','日线不足'
 return STRATEGIES[key](b,d,f,spec['parameters'],previous)
