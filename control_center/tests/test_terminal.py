import unittest,quality as q,terminal as t
class Check(unittest.TestCase):
 def test_gaps(self):
  self.assertEqual(q.gaps([2,2,3,6],0,8,2),[(0,0,1),(4,4,1),(8,8,1)])
 def test_sources(self):
  self.assertEqual(len({q.category(x) for x in ['451','DNS','429','HTTP 503','timeout','empty','schema','stale']}),8)
 def test_readonly(self):
  paths=list(q.allpaths())
  self.assertEqual(len(paths),13)
  for f,_ in paths:
   with q.db(f) as c:self.assertEqual(c.execute('pragma query_only').fetchone()[0],1)
 def test_signal(self):
  for price,status in [(None,'bad'),(2,'invalid')]:
   r=t.signal('unit','unit','unit','多',q.ms()-1000,price,1,{},'long',expire=q.ms()-100)
   self.assertEqual(r['status'],status)
   self.assertIsNone(r['confidence'])
 def test_bars(self):
  with self.assertRaises(t.HTTPException):t.bars('other')
 def test_time(self):
  self.assertFalse(t.fresh(q.ms()+60000,60))
  self.assertFalse(t.fresh(q.ms()-61000,60))

