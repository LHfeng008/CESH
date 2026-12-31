import unittest,sqlite3,contextlib,tempfile
from unittest.mock import patch
from pathlib import Path
import market_hub as hub
import repair_queue as queue
class HubTest(unittest.TestCase):
 def test_grades(self):
  t=hub.ms()
  for v,e,s in [(t,None,'HEALTHY'),(t,'ws','DEGRADED'),(t-40000,None,'STALE'),(t+40000,None,'STALE'),(None,None,'MISSING'),(None,'offline','UNAVAILABLE'),(None,'451','RESTRICTED')]:
   self.assertEqual(hub.grade(v,30,e),s)
 def test_expired(self):
  r=dict(status='long',expires=hub.ms()-1)
  hub.protect(dict(signals=[r]))
  self.assertEqual(r['status'],'invalid')
 def test_block(self):
  r=dict(status='short',signal_time=hub.ms(),expires=hub.ms()+60000,evidence={})
  hub.protect(dict(signals=[r]))
  self.assertEqual(r['status'],'bad')
 def test_schema(self):
  v=hub.distribute({})
  self.assertTrue(all(set('exchange market_type instrument_id symbol timeframe event_time received_time source data_quality is_closed is_backfilled'.split())<=r.keys() for r in v))
  self.assertEqual(len({(r['exchange'],r['market_type'],r['symbol'],r['timeframe']) for r in v if r['kind']=='kline'}),64)
  self.assertFalse(any(r['kind'] in ('buy','sell') for r in v if r['market_type']=='spot' and r['exchange']=='okx'))
 def test_offline(self):
  self.assertNotIn('HEALTHY',{r['data_quality'] for r in hub.distribute({}) if r['kind']=='kline'})
 def test_queue_idempotent(self):
  with contextlib.closing(sqlite3.connect(':memory:')) as c:
   c.execute('create table jobs(symbol,start,stop,state,tries,verified,next,error,primary key(symbol,start))')
   for _ in range(2):queue.plan(c,'ETHUSDT',None)
   self.assertEqual(c.execute('select count(*) from jobs').fetchone()[0],1)
   with tempfile.TemporaryDirectory() as d,patch.object(queue,'DIR',Path(d)),patch.object(queue,'PublicHTTPS') as http:
    (Path(d)/'pause').touch()
    queue.run(c,1);http.assert_not_called()
 def test_bounded(self):
  for r in hub.tasks():
   self.assertLessEqual(r['tries'],3)
   self.assertLessEqual(r['expected'],5)
 def test_history(self):
  self.assertFalse(any(r['is_backfilled'] for r in hub.distribute({})))
