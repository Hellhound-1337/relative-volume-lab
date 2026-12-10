import csv
from fractions import Fraction
from io import StringIO
from pathlib import Path
import unittest

from forge_app import evaluate
from forge_replay import export_csv
from forge_view import DEFAULT, render_report

FILE = Path(__file__).with_name('reference-minimum-fictional.csv')
SETTINGS = DEFAULT | dict(feed='QA-FICTION',symbol='MINIMUM',series='ref-1',unit='fictional_units',
                         asof='2024-03-12T14:30:00Z',lookback='3',minimum='2')


class ReferenceMinimumTest(unittest.TestCase):
    def test_dst_references_zero_missing_flagged_and_no_backfill(self):
        with FILE.open() as source:
            rows=list(csv.DictReader(source))
        def observations(day):
            return [row for row in rows if row['session_date']==day]
        ref0=observations('2024-03-07')
        ref1=observations('2024-03-08')
        target=observations('2024-03-12')
        self.assertEqual((ref0[1]['bar_end_utc'][-9:],target[1]['bar_end_utc'][-9:]),('15:30:00Z','14:30:00Z'))
        self.assertEqual([ref0[1]['executed_volume'],ref1[1]['executed_volume']],['0',''])
        out=evaluate(FILE.read_bytes(),SETTINGS)
        first,last=out['rows']
        self.assertEqual(first['relative'],str(Fraction(int(target[0]['executed_volume']),
                                                         (int(ref0[0]['executed_volume'])+int(ref1[0]['executed_volume']))//2)))
        self.assertEqual(last['actual'],180)
        self.assertEqual(last['history'],[['2024-03-07',0]])
        self.assertEqual(last['excluded'],[['2024-03-08','reported_missing'],['2024-03-11','flagged']])
        self.assertNotIn('2024-03-06',out['window_dates'])
        self.assertEqual(last['status'],'insufficient_history')
        self.assertIsNone(last['baseline'])
        self.assertIsNone(last['relative'])
        self.assertIsNone(last['above_threshold'])
        exported=list(csv.DictReader(StringIO(export_csv(out))))[1]
        self.assertEqual((exported['baseline'],exported['eligible'],exported['relative']),('','1',''))
        self.assertIn('1 of 2 required',render_report(out))
        self.assertIn('Withheld: insufficient references',render_report(out))

    def test_flag_override_and_below_floor_remain_separate(self):
        include=evaluate(FILE.read_bytes(),SETTINGS | {'flags':'include'})
        self.assertEqual(include['rows'][1]['relative'],str(Fraction(180,(0+90)//2)))
        cum=evaluate(FILE.read_bytes(),SETTINGS | {'flags':'include','mode':'cumulative'})
        self.assertEqual(cum['rows'][1]['relative'],str(Fraction(120+180,(100+180+90)//2)))
        small=evaluate(FILE.read_bytes(),SETTINGS | {'minimum':'1'})
        self.assertEqual((small['rows'][1]['baseline'],small['rows'][1]['status']),('0','below_volume_floor'))
