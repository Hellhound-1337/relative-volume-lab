"""Fixed-completed-slot rolling range over exact feed/continuity identities."""
import hashlib
import json
from datetime import timedelta

import forge_replay as r


def compare(panel, identity, asof, mode, method, lookback, minimum, floor, flags, weekday, threshold, *, count):
    target=r.analyze(panel,identity,asof,mode,method,lookback,minimum,floor,flags,weekday,threshold,only_last=True)
    schedule=next(s for k,s in panel.items() if k[:4]==identity and k[-1].isoformat()==target['target_date'])
    selected=sorted((k[-1],s) for k,s in panel.items() if k[:4]==identity and s.start<=schedule.start)[-count:]
    completed=target['completed_bars']
    rows=[]
    for date,session in selected:
        row=dict(date=date.isoformat(),position=completed,source_gap=session.implicit_calendar_gap,
                 schedule_shape='/'.join(map(str,session.shape())),quality=None,
                 actual=None,relative=None,baseline=None,eligible=None,above_threshold=None)
        if session.shape()!=schedule.shape() or session.slots<completed:
            row.update(status="incompatible_schedule",assessment="Not compared; different session clock or length.")
        else:
            position=session.start+timedelta(minutes=completed*session.minutes)
            result=(target if session is schedule else r.analyze(panel,identity,r.utc(position),mode,method,
                    lookback,minimum,floor,flags,weekday,threshold,only_last=True))
            last=result['rows'][-1]
            row.update({k:last[k] for k in ('actual','relative','quality','status','baseline','eligible','above_threshold')})
            row.update(bar_end_utc=last['bar_end_utc'],bar_end_local=last['bar_end_local'],
                       visible_window_sha256=result['visible_window_sha256'],
                       uncertainty_support='Withheld' if row['relative'] is None else
                         'Minimum reference support' if row['eligible']==minimum else 'Above minimum reference support')
        rows.append(row)
    digest=hashlib.sha256(json.dumps(rows,separators=(',',':'),sort_keys=True).encode()).hexdigest()
    return dict(schema="q06-rolling-volume-1",identity=target['identity'],as_of_utc=asof,
       compare_slot=completed, mode=mode, settings=target['settings'], calendar_profile=target['calendar_profile'],
       date_limit=count, rows=rows, visible_range_sha256=digest,
       scope="Earlier dates use the same completed slot and only their own earlier reference dates. No prices, forecasts, trading utility, or implied confidence levels.")
