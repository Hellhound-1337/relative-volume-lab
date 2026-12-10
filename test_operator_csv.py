import csv,io,json,pathlib,subprocess,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parent
DEMO=ROOT/"fictional-input.csv"
def cli(*args,path=DEMO,asof="2042-01-13T15:35:00Z"):
 return subprocess.run([sys.executable,"-B","operator_csv.py","--input",str(path),"--symbol","SYNTH-ALPHA","--as-of",asof,
   "--lookback","4","--min-history","2","--min-baseline","1",*args],cwd=ROOT,capture_output=True,timeout=5)
class Entry(unittest.TestCase):
 def report(self,*args,**more):
    r=cli(*args,**more);self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)
 def test_hand_calculated_bar_and_short_exclusion(self):
    d=self.report();rows=d["rows"]
    self.assertEqual(d["as_of_completed_bars"],3)
    self.assertEqual([(r["actual"],r["baseline_exact"],r["ratio_exact"],r["status"]) for r in rows],
      [(0,"30","0","ok"),(None,"30",None,"missing_current"),(90,"40","9/4","ok")])
    self.assertEqual(rows[0]["excluded_missing_dates"],["2042-01-10"])
    self.assertEqual(rows[0]["excluded_flagged_dates"],["2042-01-09"])
    self.assertEqual(rows[0]["scheduled_window_count"],4)
    self.assertNotIn("2042-01-08",str(rows))
    self.assertEqual([x["volume"] for x in rows[1]["history"]],[30,0,60])
    self.assertEqual(d["oracle_rows"],3)
 def test_cumulative_missing_and_no_backfill(self):
    d=self.report("--mode","cumulative","--method","mean")
    self.assertEqual([(r["actual"],r["baseline_exact"],r["ratio_exact"]) for r in d["rows"]],[(0,"30","0"),(None,"45",None),(None,"100",None)])
    d=self.report("--lookback","2")
    self.assertEqual(d["rows"][0]["status"],"insufficient_history")
    self.assertEqual(d["rows"][0]["eligible_baseline_count"],0)
 def test_future_unselected_symbol_and_order_do_not_change_bytes(self):
    b=cli().stdout
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
      out=pathlib.Path(tmp)/"future.csv"; lines=DEMO.read_text().splitlines()
      rows=[s.replace(",777",",999999").replace(",987",",12345").replace(",123",",678") if ("16:00:00Z" in s or "2042-01-14" in s or "SYNTH-BETA" in s) else s for s in lines[1:]]
      out.write_text(lines[0]+"\n"+"\n".join(reversed(rows))+"\n")
      r=cli(path=out)
      self.assertEqual(r.returncode,0,r.stderr)
      self.assertEqual(r.stdout,b)
 def test_timezone_duplicate_and_bounds_fail_closed(self):
    for asof in ("2042-01-13T15:35:00","2042-01-13T15:35:00+00:00","2042-01-13T14:29:59Z","2042-01-13T20:30:01Z","2042-02-30T15:30:00Z"):
      r=cli(asof=asof);self.assertEqual(r.returncode,2);self.assertFalse(r.stdout)
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
      out=pathlib.Path(tmp)/"invalid.csv"; b=DEMO.read_text()
      for x in (b+b.splitlines()[1]+"\n",b.replace("14:30:00Z","14:30:00+00:00",1),b.replace("14:30:00Z","14:31:00Z",1),b.replace("SYNTH-ALPHA","REAL",1)):
       out.write_text(x);r=cli(path=out);self.assertEqual(r.returncode,2);self.assertFalse(r.stdout)
    self.assertEqual(self.report()["oracle_rows"],3)
 def test_csv_exact_null_vs_zero_and_repeat(self):
    a=cli("--format","csv");b=cli("--format","csv")
    self.assertEqual(a.returncode,0);self.assertEqual(a.stdout,b.stdout)
    rows=list(csv.DictReader(io.StringIO(a.stdout.decode())))
    self.assertEqual([(r["bar_number"],r["actual"],r["ratio_exact"]) for r in rows],[("1","0","0"),("2","",""),("3","90","9/4")])
    prev=self.report(asof="2042-01-13T15:29:59Z")
    self.assertEqual([r["bar_number"] for r in prev["rows"]],[1,2])
if __name__=="__main__":unittest.main()
