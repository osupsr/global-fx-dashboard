import unittest, datetime as dt
from update import analyze,rsi
class Test(unittest.TestCase):
 def test_rsi(self):
  self.assertEqual(rsi(list(range(30))),100)
  self.assertEqual(rsi([1]*30),50)
 def test_analysis(self):
  rows=[{'date':str(dt.date(2020,1,1)+dt.timedelta(days=i)), 'USD':1000+i/10} for i in range(2000)]
  a=analyze(rows,'USD'); self.assertAlmostEqual(a['ma']['20'],1198.95); self.assertEqual(a['history']['5']['percentile'],100); self.assertEqual(sum(x['weight'] for x in a['bands'] if x['side']=='매수'),100)
