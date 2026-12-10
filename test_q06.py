from dataclasses import replace
from fractions import Fraction
import unittest
import q06 as q
class TestQ06(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=q.fixture();cls.day=cls.rows[-1].day
    def test_exact_independent_oracle_matrix(self):
        checks=0
        for row in self.rows:
            for j in range(q.SLOTS[row.kind]):
                for args in (('bar','median',12,4,30,True,False),('cumulative','mean',12,4,30,True,False),
                             ('bar','mean',18,2,50,False,True),('cumulative','median',6,2,80,True,True)):
                    z=q.analyze(self.rows,row.day,j,*args)
                    x,n,b=q.oracle(self.rows,row.day,j,*args)
                    self.assertEqual((z['ratio_exact'],z['eligible_baseline_count'],z['baseline_exact']),
                                     (str(x) if x is not None else None,n,str(b) if b is not None else None))
                    checks+=1
        self.assertEqual(checks,3212)
    def test_zero_versus_missing_and_cumulative(self):
        z=q.analyze(self.rows,self.day,3);m=q.analyze(self.rows,self.day,4)
        self.assertEqual((z['actual'],z['ratio_exact'],z['status']),(0,'0','ok'))
        self.assertEqual((m['actual'],m['ratio_exact'],m['status']),(None,None,'missing_current'))
        self.assertEqual(q.analyze(self.rows,self.day,5,'bar')['status'],'ok')
        self.assertEqual(q.analyze(self.rows,self.day,5,'cumulative')['status'],'missing_current')
    def test_floor_not_division_by_zero(self):
        xs=[replace(s,bars=tuple(0 for _ in s.bars),flagged=False) for s in self.rows]
        v=q.analyze(xs,self.day,3)
        self.assertEqual(v['baseline_exact'],'0');self.assertEqual(v['status'],'below_minimum_baseline')
        self.assertIsNone(v['ratio_exact'])
    def test_predeclared_flagged_sensitivity(self):
        a=q.analyze(self.rows,self.day,6,method='mean')
        b=q.analyze(self.rows,self.day,6,method='mean',exclude_flagged=False)
        self.assertGreater(Fraction(b['baseline_exact']),Fraction(a['baseline_exact']))
        self.assertEqual(len(a['excluded_flagged_dates']),1)
    def test_fewer_matches_for_short_sessions(self):
        short=self.rows[36];a=q.analyze(self.rows,short.day,6,min_history=8)
        self.assertEqual(a['session_kind'],'short')
        self.assertTrue(all(next(s.kind for s in self.rows if s.day.isoformat()==x['session'])=='short' for x in a['history']))
        self.assertEqual(a['status'],'insufficient_history')
        with self.assertRaises(ValueError):q.analyze(self.rows,short.day,7)
    def test_time_prefix(self):
        source=self.rows;target=source[-5]; b=3
        future=[replace(s,bars=tuple(9999 for _ in s.bars)) if s.day>target.day else
                replace(s,bars=s.bars[:b+1]+tuple(9999 for _ in s.bars[b+1:])) if s.day==target.day else s for s in source]
        args=('cumulative','mean',12,4,30,True,False)
        self.assertEqual(q.analyze(source,target.day,b,*args),q.analyze(future,target.day,b,*args))
    def test_invalid_schedules(self):
        with self.assertRaises(ValueError):q.validate(self.rows+[self.rows[-1]])
        with self.assertRaises(ValueError):q.validate([replace(self.rows[0],bars=(-1,)*13)])
if __name__=='__main__':unittest.main()
