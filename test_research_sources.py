from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import forge_app as app
import forge_replay as r
import research_sources as s


def m(rights=True,acquired='2025-11-08T00:00:00Z'):
    return json.dumps(dict(archive_label='AUTHORED FORMAT TEST ONLY',
        source_reference='https://example.invalid/fictional-format-contract',
        calendar_profile='utc-24h-spot',volume_unit='executed_base_e8',rights_attested=rights,
        acquired_utc=acquired,provenance_note='Invented numbers for parser validation, no provider or actual trades.')).encode()


class VolumeProfile(unittest.TestCase):
    def test_24h_exact_oracle_and_dates(self):
        p=r.parse(s.fixture())
        vals=s.counts(p)
        self.assertEqual((vals['expected_slots'],vals['measured_zero'],vals['explicit_missing'],
                          vals['unlisted_gap'],vals['contiguous_utc_calendar_gaps']),(120,1,1,25,1))
        report=r.analyze(p,s.FIX_ID,s.FIX_ASOF,lookback=3,minimum=2)
        self.assertEqual([x['relative'] for x in report['rows']],['2','0',None,None,'45/44'])
        self.assertEqual(report['rows'][0]['excluded'],[['2025-11-03','unlisted_gap']])
        self.assertEqual(report['window_dates'],['2025-11-02','2025-11-03','2025-11-04'])
        cum=r.analyze(p,s.FIX_ID,s.FIX_ASOF,mode='cumulative',lookback=3,minimum=2)
        self.assertIsNone(cum['rows'][-1]['relative'])
        self.assertIn('24-hour',report['calendar_profile'])

    def test_midnight_not_ambiguous_and_improper_tz_rejected(self):
        p=r.parse(s.fixture())
        a=r.analyze(p,s.FIX_ID,'2025-11-05T00:00:00Z',lookback=4,minimum=2)
        self.assertEqual(a['target_date'],'2025-11-04')
        self.assertEqual(a['completed_bars'],24)
        with self.assertRaisesRegex(ValueError,'UTC 00:00'):
            r.parse(s.fixture().replace(b',UTC,',b',America/New_York,',1))

    def test_provenance_declared_not_source_verified_and_atomic(self):
        raw=s.fixture().replace(b'fictional_base_e8',b'executed_base_e8')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            for bad in (m(False),m(acquired='2025-11-01T00:00:00Z')):
                with self.assertRaises(ValueError): s.install(path,raw,bad)
            with self.assertRaises(ValueError):s.install(path,s.fixture(),m())
            proof=s.install(path,raw,m())
            self.assertFalse(proof['source_verified'])
            self.assertEqual(proof['raw_sha256'],s.hashb(raw))
            self.assertEqual(proof['availability']['unlisted_gap'],25)
            version=(path/s.STATE).read_bytes()
            with self.assertRaises(ValueError):s.install(path,b'quotes,asks\n1,2',m())
            self.assertEqual((path/s.STATE).read_bytes(),version)
            self.assertEqual(s.load(path)[1]['raw_sha256'],proof['raw_sha256'])
            raw2=raw.replace(b',20500000000\r\n',b',30500000000\r\n')
            self.assertNotEqual(raw2,raw)
            s.install(path,raw2,m())
            self.assertEqual((path/s.PRIOR).read_bytes(),version)
            self.assertEqual(s.load(path,True)[1]['raw_sha256'],proof['raw_sha256'])

    def test_final_missing_preserved_and_no_unobserved_tail_extension(self):
        raw=s.fixture().replace(b'fictional_base_e8',b'executed_base_e8')
        lines=raw.splitlines()
        lines[-1]=lines[-1].rsplit(b',',1)[0]+b','
        raw=b'\n'.join(lines)+b'\n'
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            data=s.install(path,raw,m())
            self.assertEqual(data['latest_asof'],'2025-11-06T00:00:00Z')
            self.assertEqual(data['latest_measured_bar_utc'],'2025-11-05T23:00:00Z')
            fields=app.chosen('archive',path)
            report=app.checked(fields,path)
            self.assertEqual(report['rows'][-1]['quality'],'reported_missing')
            self.assertIsNone(report['rows'][-1]['relative'])
            self.assertEqual(report['rows'][1]['relative'],'0')
            with self.assertRaisesRegex(ValueError,'beyond the last reported'):
                app.checked({**fields,'asof':'2025-11-06T01:00:00Z'},path)
            cmd=[sys.executable,'-B','forge_app.py','--archive-status','--state-dir',d,
                 '--expect-archive-sha256',s.hashb(raw),'--expect-manifest-sha256',s.hashb(m())]
            self.assertTrue(json.loads(subprocess.check_output(cmd))['expected_fingerprints_match'])
            fail=subprocess.run(cmd[:-1]+['0'*64],capture_output=True)
            self.assertNotEqual(fail.returncode,0)
            self.assertIn(b'no longer match',fail.stderr)

    def test_absent_or_malformed_cache_does_not_imply_zero(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            with self.assertRaises(s.ArchiveUnavailable):s.load(path)
            (path/s.STATE).write_text('[]')
            with self.assertRaisesRegex(ValueError,'schema mismatch'):s.load(path)

    def test_actual_primary_fictional_mode(self):
        r=json.loads(subprocess.check_output([sys.executable,'-B','forge_app.py','--source','demo_utc']))
        self.assertEqual(r['input_type'],'fictional_utc_24h')
        self.assertEqual(r['rows'][0]['relative'],'2')
        self.assertEqual(r['source_provenance']['availability']['contiguous_utc_calendar_gaps'],1)


if __name__=='__main__':unittest.main()
