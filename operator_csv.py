"""Bounded Q06 relative volume for fictional CSVs and an explicit UTC as-of."""
import argparse,csv,hashlib,io,json,re,sys
from datetime import date,datetime,time,timedelta,timezone
from pathlib import Path
import q06

HEADERS=("symbol","session_date","session_kind","flagged","bar_end_utc","volume")
SYMBOLS=("SYNTH-ALPHA","SYNTH-BETA")
MAX_BYTES=262144
MAX_ROWS=2500
MAX_SESSIONS=120
MAX_VOLUME=1_000_000_000
START=time(14,tzinfo=timezone.utc)
STAMP=re.compile(r"20[4-9][0-9]-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",re.ASCII)
DAY=re.compile(r"20[4-9][0-9]-[0-9]{2}-[0-9]{2}",re.ASCII)
CSV_FIELDS=("symbol","target","as_of_utc","as_of_completed_bars","mode","baseline_method","lookback","min_history","min_baseline","same_weekday","exclude_flagged","as_of_input_sha256","session_kind","flagged_current","bar_number","bar_end_utc","actual","eligible_baseline_count","scheduled_window_count","excluded_flagged_count","excluded_missing_count","status","baseline_exact","ratio_exact")

def date_utc(s):
    if not isinstance(s,str) or not DAY.fullmatch(s):raise ValueError("Expected fictional ISO session date in 2040–2099.")
    return date.fromisoformat(s)

def stamp(s):
    if not isinstance(s,str) or not STAMP.fullmatch(s):raise ValueError("Use explicit UTC YYYY-MM-DDTHH:MM:SSZ in 2040–2099.")
    return datetime.fromisoformat(s[:-1]+"+00:00")

def clock(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")

def serial(d):
    return json.dumps(d,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False)

def parse(raw):
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("CSV must be nonempty and no larger than 256 KiB.")
    panel={}
    r=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if tuple(next(r,[]))!=HEADERS:raise ValueError("Unexpected CSV header.")
    for n,row in enumerate(r,2):
        if n>MAX_ROWS+1 or len(row)!=6 or any(len(x)>64 for x in row):
            raise ValueError("CSV row shape or row count exceeded.")
        symbol,source_date,kind,flag,end,value=row
        if symbol not in SYMBOLS or kind not in q06.SLOTS or flag not in ("0","1"):
            raise ValueError(f"Invalid fictional symbol or schedule metadata on CSV row {n}.")
        d=date_utc(source_date); when=stamp(end)
        offset=(when-datetime.combine(d,START)).total_seconds()
        if offset<=0 or offset%1800 or offset>q06.SLOTS[kind]*1800:
            raise ValueError(f"Bar end is outside the declared synthetic UTC schedule on CSV row {n}.")
        j=int(offset//1800)-1
        if value=="":
            volume=None
        elif re.fullmatch(r"[0-9]{1,10}",value,re.ASCII) and int(value)<=MAX_VOLUME:
            volume=int(value)
        else:raise ValueError(f"Invalid volume on CSV row {n}; use a bounded nonnegative integer or blank.")
        key=(symbol,d)
        if key not in panel:
            if len(panel)>=MAX_SESSIONS:raise ValueError("Too many symbol-session pairs.")
            panel[key]=(kind,flag,{})
        old,oldflag,bars=panel[key]
        if (old,oldflag)!=(kind,flag):raise ValueError(f"Inconsistent metadata on CSV row {n}.")
        if j in bars:raise ValueError(f"Duplicate symbol/session/bar on CSV row {n}.")
        bars[j]=volume
    if not panel:raise ValueError("CSV contains no scheduled sessions.")
    return panel

def result(panel,symbol,asof,a):
    now=stamp(asof);day=now.date()
    if (symbol,day) not in panel:raise ValueError("The selected symbol and as-of UTC date must have a declared session.")
    target_kind=panel[(symbol,day)][0]
    offs=(now-datetime.combine(day,START)).total_seconds()
    if not 1800<=offs<=q06.SLOTS[target_kind]*1800:
        raise ValueError("As-of must be after the first completed bar and no later than the scheduled close.")
    slots=int(offs//1800)
    ss=[]
    for (sym,d),(kind,flag,bar) in sorted(panel.items()):
        if sym!=symbol or d>day:continue
        vals=tuple(bar.get(j) if d<day or j<slots else None for j in range(q06.SLOTS[kind]))
        ss.append(q06.Session(d,kind,flag=="1",vals))
    payload_input=[[s.day.isoformat(),s.kind,s.flagged,list(s.bars)] for s in ss]
    pinned=hashlib.sha256(serial([symbol,asof,payload_input]).encode("ascii")).hexdigest()
    r=q06.report(ss,day,slots,a.mode,a.method,a.lookback,a.min_history,a.min_baseline,not a.include_flagged,a.same_weekday)
    for row in r["rows"]:
        row["bar_end_utc"]=clock(datetime.combine(day,START)+timedelta(minutes=row["minutes_after_open"]))
    return {**r,"schema":"q06-fictional-csv-as-of-v1","symbol":symbol,"as_of_utc":asof,
        "as_of_input_sha256":pinned,"schedule":"Fictional fixed 14:00Z open, 30-minute closes; 13 full or seven short bars. No exchange calendar.",
        "input_scope":"The digest covers normalized visible rows for the selected symbol, not the raw CSV. The selected date's future slots and later dates cannot enter scoring. Prior scheduled dates are declared by CSV rows."}

def export_csv(r):
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=CSV_FIELDS,lineterminator="\n")
    w.writeheader()
    for row in r["rows"]:
       common={k:r[k] for k in ("symbol","target","as_of_utc","as_of_completed_bars","mode","baseline_method","same_weekday","as_of_input_sha256")}
       common.update(lookback=r["window"],min_history=r["minimum_history"],min_baseline=r["minimum_baseline_volume"],
         exclude_flagged=r["exclude_predeclared_flagged_history"],excluded_flagged_count=len(row["excluded_flagged_dates"]),excluded_missing_count=len(row["excluded_missing_dates"]))
       w.writerow({**common,**{k:v for k,v in row.items() if k in CSV_FIELDS}})
    return buf.getvalue()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True,help="bounded local fictional CSV")
    p.add_argument("--symbol",choices=SYMBOLS,required=True)
    p.add_argument("--as-of",required=True,help="fictional UTC timestamp with literal Z")
    p.add_argument("--mode",choices=("bar","cumulative"),default="bar")
    p.add_argument("--method",choices=("median","mean"),default="median")
    p.add_argument("--lookback",type=int,default=12);p.add_argument("--min-history",type=int,default=4)
    p.add_argument("--min-baseline",type=int,default=30);p.add_argument("--include-flagged",action="store_true")
    p.add_argument("--same-weekday",action="store_true");p.add_argument("--format",choices=("csv","json"),default="json")
    a=p.parse_args()
    try:
        if not a.input.is_file() or a.input.is_symlink():raise ValueError("Choose a regular local CSV, not a symlink.")
        with a.input.open("rb") as f:bl=f.read(MAX_BYTES+1)
        r=result(parse(bl),a.symbol,a.as_of,a)
        out=serial(r)+"\n" if a.format=="json" else export_csv(r)
    except (OSError,ValueError,csv.Error) as e:p.exit(2,f"Q06: {e}\n")
    sys.stdout.write(out)
if __name__=="__main__":main()
