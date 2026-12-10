import csv
from fractions import Fraction
from io import StringIO, BytesIO
from pathlib import Path
import unittest
import zipfile

import forge_app
from forge_view import DEFAULT, form
import import_evaluation_bars as source

P=Path(__file__).resolve().parent


class RollingEvidence(unittest.TestCase):
    def test_new_clock_oracle_and_later_boundary(self):
        raw=(P/'forge-fixture.csv').read_bytes()
        fields=DEFAULT|{'days':'8'}
        r=forge_app.evaluate(raw,fields,rolling=True)
        pair=forge_app.evaluate(raw,fields)
        self.assertEqual(r['compare_slot'],pair['completed_bars'])
        self.assertEqual(r['rows'][-1]['relative'],pair['rows'][-1]['relative'])
        self.assertTrue(any(x['status']=='incompatible_schedule' for x in r['rows']))
        self.assertEqual(r['rows'][-1]['bar_end_local'][:16],'2024-03-12T11:00')
        self.assertNotIn('2024-03-13',[x['date'] for x in r['rows']])
        self.assertIn('Same-slot rolling comparison',form(fields,r))

    def test_normalizer_has_independent_boundary_oracle(self):
        cal=b'date,close_eastern\n2026-11-25,16:00\n2026-11-27,13:00\n'
        # A deliberately missing 10:00 minute censors that full second slot.
        raw=''.join(f'11/27/2026,09:{i:02},1,1,1,1,1\n' for i in range(30,60)).encode()
        b,counts=source.normalize(raw,cal,'kibot','TEST')
        self.assertEqual((counts['fully_measured_30min'],counts['withheld_30min']),(1,19))
        rows=list(csv.DictReader(StringIO(b.decode())))
        seen=[x for x in rows if x['executed_volume']]
        self.assertEqual([(x['bar_end_utc'],x['executed_volume']) for x in seen],[('2026-11-27T15:00:00Z','30')])
        pack=BytesIO()
        with zipfile.ZipFile(pack,'w') as z:
            z.writestr('TEST_30min_sample.csv','timestamp,open,high,low,close,volume\n2026-11-27 12:30:00,1,1,1,1,40\n2026-11-27 13:00:00,1,1,1,1,99\n')
        b,counts=source.normalize(pack.getvalue(),cal,'firstrate','TEST')
        self.assertIn(b'2026-11-27T18:00:00Z,40',b)
        self.assertNotIn(b',99',b)
