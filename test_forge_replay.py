import csv
import http.client
import io
import json
import re
import subprocess
import sys
import unittest
from urllib.parse import urlencode

from forge_replay import FIXTURE, parse, analyze, export_csv
from forge_view import DEFAULT

IDENTITY=("SYNTH-ET","DEMO-A","v1","fictional_units")
ASOF="2024-03-12T15:02:00Z"
RAW=FIXTURE.read_bytes()


class ReplayTest(unittest.TestCase):
    def run_case(self, raw=RAW, **kw): return analyze(parse(raw),IDENTITY,kw.pop("asof",ASOF),minimum=2,**kw)
    def test_independently_calculated_dated_baseline(self):
        doc=self.run_case()
        first, second, missing=doc["rows"]
        # Matched unflagged regular historical 10 ET prints = 95 and 110.
        self.assertEqual([first["actual"],first["baseline"],first["relative"]],[205,"205/2","2"])
        self.assertEqual([first["bar_end_local"], first["bar_end_utc"]],
                         ["2024-03-12T10:00:00-04:00","2024-03-12T14:00:00Z"])
        self.assertEqual(first["history"],[["2024-03-06",95],["2024-03-08",110]])
        self.assertEqual(first["excluded"],[["2024-03-07","flagged"]])
        self.assertNotIn("2024-03-11",doc["window_dates"])
        self.assertEqual([second["actual"],second["quality"],second["baseline"],second["relative"]],[0,"explicit_zero","10","0"])
        self.assertEqual([missing["actual"],missing["quality"],missing["status"],missing["relative"]],
                         [None,"reported_missing","missing_current",None])
        self.assertTrue(first["above_threshold"])
    def test_clock_and_cumulative_gap(self):
        self.assertEqual(len(self.run_case(asof="2024-03-12T14:59:59Z")["rows"]),2)
        self.assertEqual(len(self.run_case(asof="2024-03-12T15:00:00Z")["rows"]),3)
        for invalid in ("2024-03-12T13:59:59Z","2024-03-12T20:00:01Z","2024-03-12T15:00:00"):
            with self.assertRaises(ValueError):self.run_case(asof=invalid)
        doc=self.run_case(asof="2024-03-12T16:01:00Z",mode="cumulative",method="mean")
        self.assertEqual(doc["rows"][1]["relative"],"82/45") # 205 / mean(95,130)
        self.assertEqual(doc["rows"][3]["quality"],"unlisted_gap+reported_missing")
        self.assertIsNone(doc["rows"][4]["actual"])
        self.assertEqual(self.run_case(asof="2024-03-12T16:01:00Z")["rows"][4]["actual"],390)
    def test_future_and_other_feed_mutation_invariance(self):
        raw=RAW.replace(b"2024-03-12T16:00:00Z,390",b"2024-03-12T16:00:00Z,777").replace(
            b"2024-03-13T14:00:00Z,900",b"2024-03-13T14:00:00Z,990").replace(b"SYNTH-OTHER",b"SYNTH-THIRD")
        self.assertEqual(self.run_case(),self.run_case(raw))
    def test_zero_floor_gap_off_grid_and_dst(self):
        line=RAW.splitlines()[1]
        for mutated in (RAW+b"\n"+line+b"\n",RAW.replace(b"2024-03-12T14:00:00Z",b"2024-03-12T14:01:00Z",1),
                          RAW.replace(b"09:30,16:00",b"09:29,16:00",1),
                          RAW.replace(b"fictional_units",b"quoted_size",1)):
            with self.assertRaises(ValueError): parse(mutated)
        for day,clock in [("2024-03-10","02:30"),("2024-11-03","01:30")]:
            header=RAW.splitlines()[0].decode()
            row=f"DST,X,1,executed_shares,{day},America/New_York,{clock},05:30,30,0,,"
            with self.assertRaisesRegex(ValueError,"Ambiguous|nonexistent"):
                parse((header+"\n"+row+"\n").encode())
        zero=RAW.replace(b"2024-03-08T15:30:00Z,20",b"2024-03-08T15:30:00Z,0",1)
        self.assertEqual(self.run_case(zero)["rows"][1]["status"],"below_volume_floor")
    def test_export_exact_units_and_gaps(self):
        doc=self.run_case(asof="2024-03-12T16:01:00Z")
        tab=list(csv.DictReader(io.StringIO(export_csv(doc))))
        self.assertEqual([(r["quality"],r["relative"]) for r in tab[:4]],
                         [("observed","2"),("explicit_zero","0"),("reported_missing",""),("unlisted_gap","")])
        self.assertEqual(tab[0]["unit"],"fictional_units")
        self.assertEqual(tab[0]["visible_window_sha256"],doc["visible_window_sha256"])


class WorkbenchTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=subprocess.Popen([sys.executable,"-B","forge_app.py","--port","0"],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        cls.port=int(re.search(r"127.0.0.1:(\d+)",cls.p.stdout.readline())[1])
    @classmethod
    def tearDownClass(cls):
        cls.p.terminate();cls.p.communicate(timeout=5)
    def send(self,path,data=None,headers=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)
        try:
            base={"Content-Type":"application/x-www-form-urlencoded","Origin":f"http://127.0.0.1:{self.port}"}
            conn.request("GET" if data is None else "POST",path,None if data is None else urlencode(data), base | (headers or {}))
            resp=conn.getresponse()
            return resp.status,dict(resp.getheaders()),resp.read()
        finally:conn.close()
    def test_browser_result_and_parity(self):
        self.assertIn(b"Relative Volume Workbench",self.send("/")[2])
        self.assertEqual(self.send("/sample.csv")[2],RAW)
        opts=DEFAULT | {"source":"operator","csv":RAW.decode()}
        s,h,b=self.send("/run",opts)
        self.assertEqual(s,200)
        for expected in (b"2.0000", b"explicit zero", b"reported missing",b"America/New_York"):
            self.assertIn(expected,b)
        s,h,b=self.send("/result.json",opts)
        self.assertEqual(s,200)
        self.assertIn("attachment",h["Content-Disposition"])
        data=json.loads(b)
        self.assertEqual(data["rows"][0]["relative"],"2")
        self.assertEqual(data["input_type"],"operator_local_csv")
        self.assertEqual(self.send("/result.csv",opts)[2].decode(),export_csv(data))
        self.assertEqual(h["Cache-Control"],"no-store")
    def test_refuses_foreign_metadata_and_untrusted_content(self):
        self.assertEqual(self.send("/run",DEFAULT,{"Origin":"null"})[0],403)
        self.assertEqual(self.send("/run",DEFAULT,{"Sec-Fetch-Site":"cross-site"})[0],403)
        marker="</textarea><p>not HTML</p>"
        s,h,b=self.send("/result.json",DEFAULT | {"csv":marker,"source":"operator"})
        self.assertEqual(s,422);self.assertNotIn("Content-Disposition", h)
        self.assertNotIn(marker.encode(),b)
        self.assertIn(b"&lt;/textarea&gt;",b)
        self.assertEqual(self.send("/result.json",DEFAULT | {"feed":"NO-SUCH-IEX"})[0],422)
