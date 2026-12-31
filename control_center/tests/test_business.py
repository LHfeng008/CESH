import unittest
from business import pending,resources,annotate,recent_runtime
from terminal import view,ms
from quality import db
from repair_queue import TB
class Verification(unittest.TestCase):
 def test_snapshot(self):
  d=view()
  self.assertEqual(d['formal'],12)
  self.assertEqual(len(d['modules']),16)
  self.assertTrue(all(m['business'] in {'HEALTHY','DEGRADED','FAILED','BLOCKED','DISABLED','ARCHIVED','WARMING_UP','IDLE'} for m in d['modules']))
  self.assertEqual(d['resources']['unique'],len({p['pid'] for m in d['modules'] for p in m.get('processes',[])}))
 def test_cpu(self):
  d=view()
  for r in d['modules']:
   for p in r.get('processes',[]):
    self.assertAlmostEqual(p['cpu_pct']/d['resources']['logical'],p['normalized'],delta=.006)
 def test_status(self):
  d=view()
  for s in d['signals']:
   if s['status']=='wait':
    self.assertTrue(s['waiting_reason'])
    self.assertLessEqual(s['next_check_time'],s['expires_at'])
    self.assertNotIn(s['evidence'].get('tag'),('退出','背景'))
    clone=s.copy()
    pending(clone,s['expires_at'],None)
    self.assertEqual(clone['status'],'invalid')
 def test_warmup(self):
  run=recent_runtime()
  self.assertEqual(len(run['runtime']),4)
  for s in run['runtime']:
   self.assertEqual(s['required_bars'],181)
   self.assertEqual(s['missing_bars'],max(181-s['synchronized_bars'],0))
   if s['missing_bars']:self.assertFalse(s['ran'])
   self.assertLessEqual(s['last_closed_bar'],run['at'])
 def test_verified_inputs(self):
  run=recent_runtime()
  with db(TB) as c:
   for r in run['runtime']:
    n=min(r['continuous_bars'],181)
    if not n:continue
    count=c.execute("""select count(*) from bars where exchange='binance' and market='perp' and interval='1m' and symbol=? and end<=? and end>? and confirmed=1 and received>=end and buy between 0 and volume""",(r['symbol'],r['end'],r['end']-n*60000)).fetchone()[0]
    self.assertEqual(count,n)
 def test_hunters(self):
  self.assertEqual(len(view()['hunters']),6)
 def test_clock(self):
  for r in view()['latency']:
   self.assertGreaterEqual(r['written'],r['received'])
   self.assertLessEqual(r['written'],ms()+1000)
