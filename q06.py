"""Synthetic relative-volume analyzer; no real prices, feeds, trades or advice."""
import argparse
from dataclasses import dataclass
from datetime import date,timedelta
from fractions import Fraction
from html import escape
import json,math,random
from pathlib import Path
SLOTS={'full':13,'short':7}
START=date(2042,1,6)
BAR_MINUTES=30

@dataclass(frozen=True)
class Session:
    day:date
    kind:str
    flagged:bool   # Known session metadata, not inferred from future volume.
    bars:tuple    # None denotes a missing scheduled observation, not zero volume.

def fixture(seed=81129):
    rng=random.Random(seed); days=[];d=START
    while len(days)<65:
        if d.weekday()<5:days.append(d)
        d+=timedelta(days=1)
    sessions=[]
    for i,d in enumerate(days):
        kind='short' if i in (7,16,26,36,46,56,62) else 'full'
        size=SLOTS[kind]; flagged=i in (27,43,58)
        # Deliberate contrast between open/close and mid-session.
        vals=[max(0,round((370+570*math.exp(-j/1.5)+420*math.exp(-(size-1-j)/1.8))
                         *(1-.055*(d.weekday()-2))*rng.uniform(.82,1.16))) for j in range(size)]
        if flagged:vals=[x*4 for x in vals]
        if i in (18,51,63):vals[2]=None
        if i in (11,45,64):vals[3]=0
        if i==64:vals[4]=None
        if i==61:vals[6]*=3
        sessions.append(Session(d,kind,flagged,tuple(vals)))
    return sessions

def validate(s):
    dates=[v.day for v in s]
    if dates!=sorted(set(dates)):raise ValueError("sessions must be unique and chronological")
    for v in s:
        if v.kind not in SLOTS or len(v.bars)!=SLOTS[v.kind] or any(
                x is not None and (type(x) is not int or x<0) for x in v.bars):
            raise ValueError("invalid schedule or bar")
    return {v.day:v for v in s}

def baseline(xs,method):
    if method=='mean':return Fraction(sum(xs),len(xs))
    ys=sorted(xs);n=len(xs)
    return Fraction(ys[n//2]+ys[(n-1)//2],2)

def aggregate(s,j,mode):
    if mode=='bar':return s.bars[j]
    prefix=s.bars[:j+1]
    return None if any(v is None for v in prefix) else sum(prefix)

def analyze(sessions,target,j,mode="bar",method="median",lookback=12,min_history=4,min_baseline=30,exclude_flagged=True,weekday=False):
    rows=validate(sessions)
    if not 0<=j<SLOTS[rows[target].kind] or mode not in ('bar','cumulative') or method not in ('mean','median'):
        raise ValueError("outside target schedule or unknown method")
    if not 1<=min_history<=lookback<=40 or not 1<=min_baseline<=1_000_000_000:
        raise ValueError("invalid baseline controls")
    current=rows[target]
    comparable=[s for s in sessions if s.day<target and s.kind==current.kind and (not weekday or s.day.weekday()==target.weekday())]
    # Window defined on matching scheduled sessions BEFORE skipping anomalous or missing values.
    recent=comparable[-lookback:]
    candidates=[];flagged=[];missing=[]
    for s in recent:
        if s.flagged and exclude_flagged:
            flagged.append(s.day.isoformat());continue
        v=aggregate(s,j,mode)
        if v is None:missing.append(s.day.isoformat())
        else:candidates.append((s.day.isoformat(),v))
    v=aggregate(current,j,mode)
    b=baseline([x for _,x in candidates],method) if candidates else None
    state=("missing_current" if v is None else "insufficient_history" if len(candidates)<min_history
           else "below_minimum_baseline" if b<min_baseline else "ok")
    ratio=Fraction(v)/b if state=='ok' else None
    return dict(session=target.isoformat(),session_kind=current.kind,flagged_current=current.flagged,
                bar_number=j+1,minutes_after_open=(j+1)*BAR_MINUTES,actual=v,
                eligible_baseline_count=len(candidates),scheduled_window_count=len(recent),
                history=[{'session':d,'volume':x} for d,x in candidates],
                excluded_flagged_dates=flagged,excluded_missing_dates=missing,status=state,
                baseline_exact=str(b) if b is not None else None,ratio_exact=str(ratio) if ratio is not None else None,
                ratio_decimal=float(ratio) if ratio is not None else None)

def oracle(sessions,target,j,mode,method,lookback,min_history,min_baseline,exclude_flagged,weekday):
    # Independently enumerate in reverse. Histogram accumulation computes median order-statistic via ranks.
    now=next(x for x in sessions if x.day==target)
    n=0;sums=0;freq={};scheduled=0
    def prefix(x):
        vals=list(x.bars[k] for k in (range(j+1) if mode=='cumulative' else (j,)))
        return sum(vals) if all(k is not None for k in vals) else None
    for row in reversed(sessions):
        if not row.day<now.day or row.kind!=now.kind or (weekday and row.day.weekday()!=now.day.weekday()):continue
        scheduled+=1
        if not (row.flagged and exclude_flagged):
            v=prefix(row)
            if v is not None:
                sums+=v;n+=1;freq[v]=freq.get(v,0)+1
        if scheduled==lookback:break
    val=prefix(now);den=None
    if n:
        if method=='mean':den=Fraction(sums,n)
        else:
            lower=(n+1)//2;upper=(n+2)//2;ranks=[];count=0
            for volume,reps in sorted(freq.items()):
                for i in (lower,upper):
                    if count<i<=count+reps:ranks.append(volume)
                count+=reps
            den=Fraction(sum(ranks),2)
    if val is None or n<min_history or den<min_baseline:return None,n,den
    return Fraction(val,1)/den,n,den

def report(sessions,day,asof,mode,method,lookback,min_history,min_baseline,exclude_flagged,weekday):
    args=mode,method,lookback,min_history,min_baseline,exclude_flagged,weekday
    rows=[analyze(sessions,day,j,*args) for j in range(asof)]
    for j,row in enumerate(rows):
        x,n,b=oracle(sessions,day,j,*args)
        assert (row["ratio_exact"],row["eligible_baseline_count"],row["baseline_exact"])==(
            str(x) if x is not None else None,n,str(b) if b is not None else None)
    return {'scope':'Fictional intraday volumes only, no financial advice, order/trading execution, live data or real session calendar.',
            'target':day.isoformat(),'as_of_completed_bars':asof,'window':lookback,'minimum_history':min_history,
            'minimum_baseline_volume':min_baseline,'mode':mode,'baseline_method':method,'same_weekday':weekday,
            'exclude_predeclared_flagged_history':exclude_flagged,
            'seasonality':'same synthetic session shape and completed half-hour; optional same-weekday filter',
            'rows':rows,'oracle_rows':len(rows)}

def render(r):
    def v(x):return 'Not shown' if x is None else str(x)
    hdr=('Bar completed','Minutes after open','Current volume','Baseline','Relative volume','Histories','Flagged skipped','Missing skipped','Status')
    items=[]
    for x in r['rows']:
        values=[x['minutes_after_open'],x['actual'],x['baseline_exact'],
                f'{x["ratio_decimal"]:.3f}×' if x['ratio_decimal'] is not None else None,x['eligible_baseline_count'],
                len(x['excluded_flagged_dates']),len(x['excluded_missing_dates']),x['status'].replace('_',' ')]
        items.append('<tr><th scope="row">'+v(x['bar_number'])+'</th>'+''.join('<td>'+escape(v(y))+'</td>' for y in values)+'</tr>')
    headers=''.join('<th scope="col">'+escape(x)+'</th>' for x in hdr)
    return ("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Q06 Synthetic Relative Volume</title><style>body{font:16px/1.55 system-ui;color:#172033;max-width:70rem;margin:auto;padding:1rem}
caption{font-weight:700;text-align:left}td,th{border-bottom:1px solid #64748b;padding:.45rem;text-align:left}section{overflow:auto}
section:focus-visible{outline:3px solid #1d4ed8}</style><main><h1>Q06 · Relative volume panel</h1>"""
        +'<p>'+escape(r['scope'])+'</p><p>Target '+escape(r['target'])+' · '+escape(r['mode'])+' · '+escape(r['baseline_method'])+
        ' baseline. Missing is never imputed as zero.</p><section tabindex="0" aria-label="Scrollable relative volume table"><table><caption>Completed bars against prior matched sessions</caption><thead><tr>'+
        headers+'</tr></thead><tbody>'+''.join(items)+'</tbody></table></section><p><a href="report.json">Full evidence and exact-value ratios</a></p></main></html>\n')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--date',type=date.fromisoformat);p.add_argument('--asof-bars',type=int)
    p.add_argument('--mode',choices=('bar','cumulative'),default='bar')
    p.add_argument('--method',choices=('mean','median'),default='median')
    p.add_argument('--lookback',type=int,default=12);p.add_argument('--min-history',type=int,default=4)
    p.add_argument('--min-baseline',type=int,default=30);p.add_argument('--same-weekday',action='store_true')
    p.add_argument('--include-flagged-history',action='store_true')
    a=p.parse_args();s=fixture();day=a.date or s[-1].day
    try:
        v=validate(s)[day]; n=a.asof_bars if a.asof_bars is not None else SLOTS[v.kind]
        if not 1<=n<=SLOTS[v.kind]:raise ValueError("as-of bars outside selected date's schedule")
        r=report(s,day,n,a.mode,a.method,a.lookback,a.min_history,a.min_baseline,not a.include_flagged_history,a.same_weekday)
        a.output.mkdir(parents=True,exist_ok=False)
        (a.output/'report.json').write_text(json.dumps(r,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        (a.output/'report.html').write_text(render(r),encoding='utf-8')
    except (KeyError,ValueError,OSError) as ex:p.error(str(ex))
if __name__=='__main__':main()
