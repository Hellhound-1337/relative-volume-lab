"""Offline availability, format and provenance for authorized executed-volume CSVs."""
from __future__ import annotations
from datetime import date,datetime,timedelta,timezone
import base64,csv,hashlib,io,json,os,tempfile
from urllib.parse import urlsplit

import forge_replay as replay

SCHEMA='q06.operator-archive.v1'
STATE='q06-authorized-archive.snapshot'
PRIOR='q06-authorized-archive.previous'
FIELDS={'archive_label','source_reference','calendar_profile','volume_unit','rights_attested','acquired_utc','provenance_note'}
FIX_ID=('FICTION-UTC','DEMO-CRYPTO','v1','fictional_base_e8')
FIX_ASOF='2025-11-05T05:00:00Z'


def fixture():
    """Exact independent oracle: target 205/median(95,110)=2 fixed-point units."""
    out=io.StringIO(newline='');w=csv.writer(out)
    w.writerow(replay.HEADER)
    first=date(2025,11,1)
    for k,baseline in enumerate((95,110,95,95,205)):
        if k==2:
            continue
        day=first+timedelta(days=k)
        utc=datetime.combine(day,datetime.min.time(),timezone.utc)
        for i in range(24):
            if k==4 and i==3:
                continue
            end=(utc+timedelta(hours=i+1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            amount=(baseline*100_000_000 if i==0 else
                    ('' if k==4 and i==2 else 0 if k==4 and i==1 else (70+4*i+k)*100_000_000))
            w.writerow([*FIX_ID,day.isoformat(),'UTC','00:00','24:00',60,0,end,amount])
    return out.getvalue().encode()


def hashb(b):return hashlib.sha256(b).hexdigest()


def bounded(path,limit):
    if not path.is_file() or path.is_symlink():
        raise ValueError('Use a regular authorized local file')
    with path.open('rb') as f: b=f.read(limit+1)
    if not 0<len(b)<=limit:raise ValueError('Local file is missing or over the byte cap')
    return b


def read_manifest(raw):
    def unique(items):
        out={}
        for k,v in items:
            if k in out:raise ValueError('Duplicate manifest key')
            out[k]=v
        return out
    m=json.loads(raw,object_pairs_hook=unique)
    if type(m) is not dict or set(m)!=FIELDS or m['rights_attested'] is not True:
        raise ValueError('Authorized archive requires exact manifest keys and explicit rights attestation')
    def text(k,limit):
        v=m[k]
        if type(v) is not str or not 1<=len(v.strip())<=limit or any(ord(x)<32 for x in v):
            raise ValueError('Unexpected manifest text field')
    for k,cap in (('archive_label',80),('source_reference',240),('provenance_note',480)):
        text(k,cap)
    u=urlsplit(m['source_reference'])
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError('Use an HTTPS public documentation reference without credentials or query strings')
    if m['calendar_profile'] not in ('utc-24h-spot','declared-venue-regular'):
        raise ValueError('Unsupported declared calendar profile')
    if (m['calendar_profile'],m['volume_unit']) not in (('utc-24h-spot','executed_base_e8'),('declared-venue-regular','executed_shares')):
        raise ValueError('Archive profile and executed-volume units must align; quotes and synthetic data do not qualify')
    acquired=replay.utc_input(m['acquired_utc'])
    if acquired>datetime.now(timezone.utc):
        raise ValueError('Use an exact UTC acquisition instant not in the future')
    return m


def validated(raw,mraw):
    m=read_manifest(mraw)
    pane=replay.parse(raw)
    ids={k[:4] for k in pane}
    if len(ids)!=1 or next(iter(ids))[3]!=m['volume_unit']:
        raise ValueError('One source/venue/continuity/volume identity per authorized snapshot')
    observed_through=replay.utc_input(m['acquired_utc'])
    if any(x.start+timedelta(minutes=(i+1)*x.minutes)>observed_through for x in pane.values() for i in x.bars):
        raise ValueError('Declared acquisition predates an admitted completed/missing bar record')
    if not any(v is not None for x in pane.values() for v in x.bars.values()):
        raise ValueError('No measured executed volume; quote-only data, gaps and unverified availability do not qualify')
    return pane,m


def counts(panel):
    out={'sessions':len(panel),'expected_slots':0,'observed_nonzero':0,'measured_zero':0,
         'explicit_missing':0,'unlisted_gap':0,'contiguous_utc_calendar_gaps':0}
    dates=sorted(k[-1] for k in panel)
    if panel and all(v.closed=='24:00' for v in panel.values()):
        out['contiguous_utc_calendar_gaps']=sum(x.implicit_calendar_gap for x in panel.values())
    for x in panel.values():
        out['expected_slots']+=x.slots
        out['observed_nonzero']+=sum(y is not None and y>0 for y in x.bars.values())
        out['measured_zero']+=sum(y==0 for y in x.bars.values())
        out['explicit_missing']+=sum(y is None for y in x.bars.values())
        out['unlisted_gap']+=x.slots-len(x.bars)
    return out


def atomic(path,b):
    fd,t=tempfile.mkstemp(prefix='.authorized-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(t,path)
    finally:
        if os.path.exists(t):os.unlink(t)


def install(state,raw,mraw):
    pane,m=validated(raw,mraw)
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=state/STATE
    y={'schema':SCHEMA,'raw_sha256':hashb(raw),'manifest_sha256':hashb(mraw),
       'csv':base64.b64encode(raw).decode(),'manifest':base64.b64encode(mraw).decode()}
    if path.exists():
        old,report=load(state)
        if report['raw_sha256']==y['raw_sha256'] and report['manifest_sha256']==y['manifest_sha256']:
            return {**report,'status':'unchanged'}
        atomic(state/PRIOR,bounded(path,replay.MAX_BYTES*2+16384))
    atomic(path,json.dumps(y,separators=(',',':')).encode())
    return {**report_for(m,pane,y),'status':'registered locally'}


class ArchiveUnavailable(ValueError):
    """The requested current or prior cache file has not been registered."""


def report_for(m,pane,e):
    done=[(x.start+timedelta(minutes=(i+1)*x.minutes),v) for x in pane.values() for i,v in x.bars.items()]
    latest=max(t for t,v in done)
    measured=max(t for t,v in done if v is not None)
    return {**m,'raw_sha256':e['raw_sha256'],'manifest_sha256':e['manifest_sha256'],
            'availability':counts(pane),'source_verified':False,'authorized_by_operator':True,
            'identity':list(next(iter(pane))[:4]),'latest_asof':replay.utc(latest),
            'latest_measured_bar_utc':replay.utc(measured),'latest_record_quality':'reported_missing' if latest>measured else 'measured',
            'scope':'Operator-attested frozen executed-volume records. File checks do not certify exchange identity, licensed redistribution or market coverage.'}


def load(state,prior=False):
    s=state/(PRIOR if prior else STATE)
    if not s.exists() and not s.is_symlink():
        raise ArchiveUnavailable('The requested private cache slot has not been registered.')
    e=json.loads(bounded(s,replay.MAX_BYTES*2+16384))
    if type(e) is not dict or set(e)!={'schema','raw_sha256','manifest_sha256','csv','manifest'} or any(
            type(v) is not str for v in e.values()) or e['schema']!=SCHEMA:
        raise ValueError('Archive snapshot schema mismatch')
    b,m=base64.b64decode(e['csv'],validate=True),base64.b64decode(e['manifest'],validate=True)
    if hashb(b)!=e['raw_sha256'] or hashb(m)!=e['manifest_sha256']:
        raise ValueError('Archive fingerprint mismatch')
    pane,manifest=validated(b,m)
    return b,{**report_for(manifest,pane,e),'profile_state':'previous' if prior else 'active'}
