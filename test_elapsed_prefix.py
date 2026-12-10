import csv
from datetime import datetime
from fractions import Fraction
import io
from pathlib import Path
import statistics
import unittest

from forge_replay import analyze,parse

DEMO=Path(__file__).with_name('elapsed-prefix-fictional.csv').read_bytes()
IDENTITY=('QA-FICTION','ELAPSED','label-1','fictional_units')
INSIDE='2024-03-11T14:17:00Z'
BOUNDARY='2024-03-11T14:30:00Z'


class ElapsedPrefixTest(unittest.TestCase):
    def q(self,raw=DEMO,asof=INSIDE,mode='bar'):
        return analyze(parse(raw),IDENTITY,asof,mode=mode,minimum=2)

    def test_partial_bin_and_exact_boundary_by_independent_median(self):
        inside=self.q()
        self.assertEqual(inside['as_of_position']['state'],'inside_unfinished_slot')
        self.assertEqual(inside['as_of_position']['seconds_elapsed_in_unfinished_slot'],1020)
        self.assertEqual(inside['as_of_position']['next_scheduled_completion_utc'],BOUNDARY)
        self.assertEqual(len(inside['rows']),1)
        self.assertEqual(inside['rows'][0]['relative'],str(Fraction(180)/statistics.median([Fraction(100),Fraction(140)])))
        closure=self.q(asof=BOUNDARY)
        self.assertEqual(closure['as_of_position']['state'],'completed_boundary')
        self.assertEqual(closure['rows'][1]['relative'],str(Fraction(210)/statistics.median([Fraction(45),Fraction(95)])))
        prefix=self.q(asof=BOUNDARY,mode='cumulative')
        self.assertEqual(prefix['rows'][1]['relative'],str(Fraction(390)/statistics.median([Fraction(145),Fraction(235)])))

    def test_full_future_inputs_cannot_alter_elapsed_report_or_fingerprint(self):
        rows=list(csv.reader(io.StringIO(DEMO.decode())))
        for r in rows[1:]:
            t=datetime.fromisoformat(r[10].replace('Z','+00:00'))
            # Subsequent second or third slots (different UTC hour before and after DST).
            if (r[4]<'2024-03-11' and (t.hour,t.minute)>(15,0) or
                r[4]=='2024-03-11' and (t.hour,t.minute)>(14,0)):
                r[11]='999'
        out=io.StringIO()
        csv.writer(out,lineterminator='\n').writerows(rows)
        mod=out.getvalue().encode()
        self.assertNotEqual(mod,DEMO)
        self.assertEqual(self.q(),self.q(mod))
        self.assertNotEqual(self.q(asof=BOUNDARY)['visible_window_sha256'],
                            self.q(mod,asof=BOUNDARY)['visible_window_sha256'])

    def test_at_close_no_next_slot_is_implied(self):
        r=self.q(asof='2024-03-11T15:00:00Z')
        self.assertEqual(r['as_of_position']['state'],'session_close')
        self.assertIsNone(r['as_of_position']['next_scheduled_completion_utc'])
        self.assertIsNone(r['as_of_position']['seconds_elapsed_in_unfinished_slot'])
