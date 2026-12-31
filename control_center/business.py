"""Business interpretation of the original transport/collector health. Never erase source warnings."""
import collections,json,time,psutil,os,math
from pathlib import Path
from quality import db,CORE,ms,YA,records,ROOT
from market_hub import DIR
def recent_runtime():
 f=DIR/'runtime.jsonl'
 try:
  with f.open('rb') as h:
   h.seek(max(0,f.stat().st_size-262144))
   for row in reversed(h.readlines()):
    try:return json.loads(row)
    except ValueError:continue
 except OSError:pass
 return {}
def pending(s,now,at):
 if s['status']!='wait':return
 e=s['evidence'];reason=s.get('invalid_reason') or '等待上游确认'
 tag=e.get('tag');end=s.get('expires')
 if end and end<=now:
  s.update(status='invalid',invalid_reason='已过原有效期',data_quality='历史或失效');return
 if not end or not s['signal_time'] or s['signal_time']>now+5000:
  s.update(status='bad',invalid_reason='缺有效期或时间异常',data_quality='数据异常');return
 if s['strategy_id']=='持仓变动' and tag in ['退出','背景','偏多','偏空']:
  s.update(status='info',invalid_reason=reason,data_quality='方向提示' if tag in ['偏多','偏空'] else '非入场事件');return
 if tag=='观察' and '不足2.5万' in reason:
  s.update(status='info',invalid_reason=reason,data_quality='原事件金额未达标');return
 if s['strategy_id'].startswith('顶底'):
  reason={'CANDIDATE':'等待颈线突破','STEP_1':'等待形态第二阶段','CONFIRMED_PATTERN':'等待回踩'}.get(e.get('stage'),reason)
  next_at=now//900000*900000+900000
 else:next_at=max(now,(at or now)+90000)
 missing='已收线数据' if '收线数据不足' in reason else 'OI 基准' if '持仓量' in reason and not e.get('oi') else None
 s.update(created_at=s['signal_time'],updated_at=at if s['source'].startswith('Hyperliquid') else now,waiting_duration=max(0,(now-s['signal_time'])//1000),waiting_reason=reason,missing_conditions=reason,missing_data=missing,next_check_time=min(next_at,end),expires_at=end,current_status='wait')
_cpu=None
def system_cpu():
 global _cpu
 current=psutil.cpu_times()
 previous=_cpu
 _cpu=current
 if not previous:return psutil.cpu_percent(interval=.08)
 delta=sum(getattr(current,k)-getattr(previous,k) for k in ('user','system','idle'))
 return round(100*(1-(current.idle-previous.idle)/delta),1) if delta>0 else None
def resources(modules):
 bypid={};associations=collections.defaultdict(set)
 for r in modules:
  for p in r.get('processes',[]):
   bypid[p['pid']]=p;associations[p['pid']].add(r['module_id'])
 cpus=psutil.cpu_count() or 1
 for r in modules:
  for p in r.get('processes',[]):
   p.update(normalized=round(p['cpu_pct']/cpus,2),shared=len(associations[p['pid']]))
 return dict(logical=cpus,system=system_cpu(),unique=len(bypid),normalized=round(sum(p['cpu_pct'] for p in bypid.values())/cpus,2),rss=round(sum(p['rss_mb'] for p in bypid.values()),1))
def metrics():
 with db(CORE) as c:
  return records(c,"""select j.name,o.event_time/1000 event,o.received_at/1000 received,o.recorded_at/1000 written
    from collection_jobs j join feed_observations o on o.id=(select id from feed_observations not indexed where job_id=j.id and data_status!='TEST' order by id desc limit 1)
    where j.name like '%/ws' and j.ends_at is null""")
def classify(r,d,run):
 k=r['module_id'];err=r.get('last_error')
 if not r['enabled']:return ('ARCHIVED' if k in ('radar','whale2','lab1','copy') else 'DISABLED','不纳入正式健康率','保留历史')
 if r.get('status')=='red' or not r.get('processes') or r.get('duplicate') or r.get('http') is False:return 'FAILED',err or '进程缺失或端口异常','核验所属进程、数据库与日志'
 if any(not v.get('readable') or v.get('error') or v.get('fresh') is False for v in r.get('databases',{}).values() if k not in ['cc','pro'] or not str(v.get('error','')).startswith('feed failures')):
  return 'DEGRADED',err or '依赖库异常','核查原始水位、迟到任务和数据源'
 if k in ('B01','T01'):
  rows=[s for s in run.get('runtime',[]) if s['strategy']=='CESH-'+k]
  if len(rows)!=2 or ms()-run.get('at',0)>135000:return 'FAILED','未收到近期检查记录','核验每分钟调度'
  if any('运行错误' in x['reason'] for x in rows):return 'FAILED','模型计算异常','检查输入与堆栈'
  if all(s['ran'] for s in rows):return 'HEALTHY','两个标的均已实际计算','区分未触发与符合条件'
  if any(ms()-x.get('end',0)>180000 for x in rows):return 'BLOCKED','闭合输入过期','核查 USD-M 推送'
  if any(x.get('missing_bars') for x in rows):return 'WARMING_UP','同步有效分钟柱未满 181 根','保持推送，缺口前数据不计为连续'
  return 'BLOCKED','依赖不完整','核查真实成交方向与时间对齐'
 if k in ('wci','history'):
  if k in d['errors'] or not d.get(k):return 'DEGRADED','结果不可读或为空','检查按需分析接口'
  return 'IDLE','结果可读，按需执行，无固定刷新周期','按需发起，未验证新任务'
 if k=='cc':
  if d['errors'] or len(d['modules'])!=16:return 'DEGRADED','聚合异常 '+','.join(d['errors']),'检查聚合源'
  return 'HEALTHY','16 项已登记，聚合接口正常，保留上游告警','上游问题查对应源'
 if k=='pro' and not d.get('pro'):return 'FAILED','覆盖接口无结果','检查 8000'
 if k=='yaobi':return 'DEGRADED','小时库仍缺部分市场，Alpha 扫描限 OKX 永续','查看妖币猎手批次质量与缺失输入'
 if k=='tb' and (not d.get('matrix') or len(d['matrix'])!=16 or d.get('tbhealth',{}).get('errors')):return 'DEGRADED','衍生品接口异常或矩阵不全','按市场检查 OI、费率、受限 REST'
 if k=='opp' and ('opps' in d['errors'] or ms()-(d.get('whale',{}).get('at') or 0)>300000):return 'BLOCKED','行情或机会源不可用','先检查巨鲸扫描'
 if err:return 'DEGRADED',err,'检查失败来源及影响范围，保留原始告警'
 return 'HEALTHY','进程、数据和原健康检查通过','继续观察'
def hunters(d):
 known=False
 try:
  mod=next(r for r in d['modules'] if r['module_id']=='yaobi')
  known=any('public_snapshots.py' in ' '.join(psutil.Process(x['pid']).cmdline()) for x in mod['processes'])
 except (KeyError,StopIteration,psutil.Error):pass
 out=[]
 for k in ['okx','binance','solana','ethereum','base','bsc']:
  rows=[r for r in d.get('movers',[]) if r['ex']==k]
  n=len(rows);valid=sum(1 for r in rows if (r.get('price') or 0)>0 and r.get('vol_1h')!=None and r['vol_1h']>=0)
  out.append(dict(market=k,valid=valid if rows else None,samples=n if rows else ('配置 1 池' if k not in ['binance','okx'] else None),scanned=0 if known else None,coverage='0%' if known and n else None,reason='仅公开小时快照，无 15m 调度' if known else '调度来源未确认',last=None,next=None))
 if d.get('alpha'):
  r=d['alpha']
  out[0].update(scanned=r['calculated'],last=r['cut'],next=r['cut']+920000,coverage=f"{100*r['calculated']/r['total']:.2f}%" if r['total'] else None,reason='Alpha 研究 · '+r['status'])
 return out

def annotate(d):
 now=ms();run=recent_runtime();d['warmup']=run
 d['hunters']=hunters(d)
 d['resources']=resources(d['modules'])
 try:d['latency']=metrics()
 except Exception as e:d['errors']['latency']=type(e).__name__
 for r in d['modules']:
  state,reason,action=classify(r,d,run)
  r.update(business=state,reason=reason,action=action)
 for s in d['signals']:
  pending(s,now,d.get('whale',{}).get('at'))
 d['waiting_counts']=dict(collections.Counter(s['waiting_reason'] for s in d['signals'] if s['status']=='wait'))
 formal=[r for r in d['modules'] if r['business'] not in ('DISABLED','ARCHIVED')]
 d['formal']=len(formal);d['healthy']=sum(r['business']=='HEALTHY' for r in formal)
 d['at']=ms()
 return d
