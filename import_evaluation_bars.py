"""Normalize an authorized local FirstRate or Kibot sample; never fetch provider data."""
import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from zoneinfo import ZoneInfo
import zipfile
import forge_replay as q
import research_sources as r

Z=ZoneInfo('America/New_York')
SOURCES={'firstrate':'https://firstratedata.com/free-intraday-data','kibot':'https://www.kibot.com/free-historical-intraday-data.html'}


def calendar(payload):
    rd=csv.reader(io.StringIO(payload.decode('utf-8-sig')),strict=True)
    if next(rd,None)!=['date','close_eastern']:raise ValueError('Expected date,close_eastern calendar header.')
    days={}
    for d,close in rd:
        date.fromisoformat(d)
        if not q.DAY.fullmatch(d) or d in days or close not in ('13:00','16:00') or len(days)>=40:
            raise ValueError('Use up to 40 unique intended regular/early-close dates.')
        days[d]=time.fromisoformat(close)
    if not days:raise ValueError('Declare at least one calendar date.')
    return days


def normalize(raw,calendar_raw,vendor,instrument):
    days=calendar(calendar_raw)
    if vendor not in SOURCES or not instrument.isascii() or not instrument.isalnum() or not (1<=len(instrument)<=12):
        raise ValueError('Source and identifier must be specified.')
    start=time(9,30)
    if vendor=='firstrate':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            member=z.getinfo(f'{instrument}_30min_sample.csv')
            if member.file_size>400000 or sum(i.filename==member.filename for i in z.infolist())!=1:
                raise ValueError('Archive timeframe file not unique or over limit.')
            rd=csv.reader(io.StringIO(z.read(member).decode('utf-8-sig')),strict=True)
            if next(rd,None)!=['timestamp','open','high','low','close','volume']:
                raise ValueError('Unexpected FirstRate header.')
            parsed=((datetime.strptime(x,'%Y-%m-%d %H:%M:%S'),v) for x,_,_,_,_,v in rd)
            step=30
            continuity='split-adj-v1'
    else:
        rd=csv.reader(io.StringIO(raw.decode('utf-8-sig')),strict=True)
        parsed=((datetime.strptime(d+' '+t,'%m/%d/%Y %H:%M'),v) for d,t,_,_,_,_,v in rd)
        step=1
        continuity='unadjusted-v1'
    feed=vendor+'-vendor'
    src=defaultdict(dict)
    for when,vol in parsed:
        d=when.date().isoformat()
        if d not in days or not (start<=when.time()<days[d]):continue
        minutes=(when.hour*60+when.minute)-(9*60+30)
        if minutes%step or when.second or minutes in src[d]:
            raise ValueError('Duplicate or malformed source bar in selected session.')
        amount=q.int_value(vol,0,1_000_000_000,'Source shares')
        src[d][minutes]=amount
    out=io.StringIO()
    w=csv.writer(out,lineterminator='\n')
    w.writerow(q.HEADER)
    complete=[]
    absent=[]
    for d,close in sorted(days.items()):
        a=datetime.fromisoformat(d+'T09:30').replace(tzinfo=Z)
        max_minutes=close.hour*60+close.minute-(9*60+30)
        meta=(feed,instrument,continuity,'executed_shares',d,'America/New_York','09:30',close.strftime('%H:%M'),'30','0')
        w.writerow((*meta,'',''))
        for j in range(0,max_minutes,30):
            items=[src[d].get(i) for i in range(j,j+30,step)]
            if None in items:
                absent.append((d,j))
                continue
            total=sum(items)
            if total>1_000_000_000:raise ValueError('Aggregated shares exceed allowed cap.')
            w.writerow((*meta,q.utc((a+timedelta(minutes=j+30)).astimezone(timezone.utc)),total))
            complete.append((d,j))
    payload=out.getvalue().encode()
    q.parse(payload)
    counts={'fully_measured_30min':len(complete),'withheld_30min':len(absent),
            'declared_sessions':len(days),'raw_sha256':r.hashb(raw),'calendar_sha256':r.hashb(calendar_raw),
            'normalized_sha256':r.hashb(payload),'feed':feed,'symbol':instrument,'continuity':continuity}
    return payload,counts


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',choices=sorted(SOURCES))
    p.add_argument('instrument')
    p.add_argument('input',type=Path)
    p.add_argument('calendar',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--expected-source-sha256',required=True)
    p.add_argument('--expected-calendar-sha256',required=True)
    a=p.parse_args()
    try:
        raw=r.bounded(a.input,1600000); cal=r.bounded(a.calendar,4096)
        if r.hashb(raw)!=a.expected_source_sha256 or r.hashb(cal)!=a.expected_calendar_sha256:
            raise ValueError('Input or calendar differs from expected exact SHA-256.')
        content,receipt=normalize(raw,cal,a.source,a.instrument)
        with a.output.open('xb') as f:f.write(content)
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as ex:p.error(str(ex))
    print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
