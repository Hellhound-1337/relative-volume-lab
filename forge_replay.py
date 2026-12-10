"""Dated, source-isolated relative-volume research. No live feed or trading."""
import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from q06 import baseline

MAX_BYTES = 128_000
MAX_ROWS = 3200
MAX_SESSIONS = 180
MAX_SLOTS = 390
MINUTES = {1, 5, 10, 15, 30, 60}
HEADER = ("feed", "symbol", "series", "unit", "session_date", "zone", "open_local", "close_local",
          "bar_minutes", "flagged", "bar_end_utc", "executed_volume")
UNITS = ("executed_shares", "fictional_units", "executed_base_e8", "fictional_base_e8")
UTC_PROFILE = {"executed_base_e8", "fictional_base_e8"}
MAX_BASE = 999_999_999_999
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", re.ASCII)
CLOCK = re.compile(r"[0-9]{2}:[0-9]{2}", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", re.ASCII)
ZONE = re.compile(r"(?:UTC|[A-Za-z_+-]+(?:/[A-Za-z0-9_+-]+){1,3})", re.ASCII)
INT = re.compile(r"[0-9]{1,12}", re.ASCII)
FIXTURE = Path(__file__).resolve().parent / "forge-fixture.csv"


def utc(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def int_value(value, low, high, label):
    if not INT.fullmatch(value) or not low <= int(value) <= high:
        raise ValueError(f"{label} requires a whole number from {low:,} through {high:,}.")
    return int(value)


def lookup_zone(name):
    if not ZONE.fullmatch(name):
        raise ValueError("Use an explicit IANA timezone, e.g. America/New_York or UTC.")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise ValueError("IANA timezone unknown or system timezone data unavailable.") from None


def local_boundary(day, value, zone):
    if not CLOCK.fullmatch(value):
        raise ValueError("Schedule clock must be HH:MM, local 24-hour time.")
    wall = datetime.combine(day, time.fromisoformat(value))
    matches = {wall.replace(tzinfo=zone, fold=f).astimezone(timezone.utc) for f in (0, 1)}
    matches = {t for t in matches if t.astimezone(zone).replace(tzinfo=None) == wall}
    if len(matches) != 1:
        raise ValueError("Ambiguous or nonexistent DST schedule boundary.")
    return matches.pop()


def utc_input(value):
    if not STAMP.fullmatch(value):
        raise ValueError("Use UTC YYYY-MM-DDTHH:MM:SSZ.")
    return datetime.fromisoformat(value[:-1] + "+00:00")


@dataclass
class Schedule:
    zone: str
    opened: str
    closed: str
    minutes: int
    flagged: bool
    start: datetime
    stop: datetime
    slots: int
    bars: dict = field(default_factory=dict)
    declared: bool = False
    implicit_calendar_gap: bool = False

    def shape(self):
        return (self.zone, self.opened, self.closed, self.minutes)


def parse(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("CSV exceeds 128,000 bytes.")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != HEADER:
            raise ValueError("CSV headers must exactly match the supplied sample format.")
        panel = {}
        zones = {}
        for n, row in enumerate(reader, 2):
            if n > MAX_ROWS + 1 or len(row) != len(HEADER) or any(len(v) > 64 for v in row):
                raise ValueError(f"Invalid shape, field length or row limit on row {n}.")
            f, s, series, unit, day, zone, start, stop, minute, flag, stamp, vol = row
            if any(not TOKEN.fullmatch(v) for v in (f, s, series)) or unit not in UNITS or flag not in ("0", "1"):
                raise ValueError(f"Unknown identity, unit or flag on row {n}.")
            if not DAY.fullmatch(day):
                raise ValueError(f"Expected YYYY-MM-DD on row {n}.")
            d = date.fromisoformat(day)
            if not 1990 <= d.year <= 2099:
                raise ValueError("Session date outside the supported 1990–2099 range.")
            length = int_value(minute, 1, 60, "Bar length")
            if length not in MINUTES:
                raise ValueError("Bar length must be one of 1, 5, 10, 15, 30, 60 minutes.")
            key = (f,s,series,unit,d)
            if key not in panel:
                if len(panel) >= MAX_SESSIONS:
                    raise ValueError("Too many identity/session pairs.")
                if zone not in zones:
                    zones[zone] = lookup_zone(zone)
                tz = zones[zone]
                whole_day=unit in UTC_PROFILE
                if whole_day and (zone,start,stop,length)!=('UTC','00:00','24:00',60):
                    raise ValueError('Fixed-point UTC profile requires UTC 00:00–24:00 on one analytical date and 60-min bars.')
                first=local_boundary(d,start,tz)
                last=local_boundary(d+timedelta(days=1),'00:00',tz) if whole_day else local_boundary(d,stop,tz)
                secs = (last-first).total_seconds()
                # This version deliberately rejects sessions that span a DST clock change.
                if last.astimezone(tz).utcoffset() != first.astimezone(tz).utcoffset():
                    raise ValueError("Sessions crossing a DST clock change are not supported.")
                if not 0 < secs <= (24 if whole_day else 20)*3600 or secs % (length*60) or secs/(length*60) > MAX_SLOTS:
                    raise ValueError("Declare an aligned, same-day schedule with at most 390 bars and 20 hours.")
                panel[key] = Schedule(zone,start,stop,length,flag=="1",first,last,int(secs/(length*60)))
            data = panel[key]
            if data.shape() != (zone,start,stop,length) or data.flagged != (flag=="1"):
                raise ValueError(f"Inconsistent declared schedule on row {n}.")
            if not stamp:
                if vol or data.declared:
                    raise ValueError(f"Invalid or repeated schedule declaration on row {n}.")
                data.declared = True
                continue
            elapsed = (utc_input(stamp)-data.start).total_seconds()
            if not 0 < elapsed <= data.slots*length*60 or elapsed % (length*60):
                raise ValueError(f"Bar end outside the declared schedule grid on row {n}.")
            slot = int(elapsed/(length*60))-1
            if slot in data.bars:
                raise ValueError(f"Duplicate completed bar on row {n}.")
            data.bars[slot] = None if vol=="" else int_value(vol,0,MAX_BASE if unit in UTC_PROFILE else 1_000_000_000,"Volume")
    except (UnicodeError,csv.Error):
        raise ValueError("Input must be valid UTF-8 CSV.") from None
    if not panel:
        raise ValueError("The CSV contains no declared sessions.")
    # This calendar declares every UTC analytical date, including weekends.
    groups={}
    for key in panel:
        if key[3] in UTC_PROFILE:
            groups.setdefault(key[:4],[]).append(key[-1])
    for identity,days in groups.items():
        first,last=min(days),max(days)
        if (last-first).days>=MAX_SESSIONS:
            raise ValueError("Continuous UTC profile exceeds the calendar bound.")
        for i in range((last-first).days+1):
            day=first+timedelta(days=i)
            key=(*identity,day)
            if key not in panel:
                if len(panel)>=MAX_SESSIONS:
                    raise ValueError("Too many identity/session pairs including explicit calendar gaps.")
                a=datetime.combine(day,time(),timezone.utc)
                panel[key]=Schedule('UTC','00:00','24:00',60,False,a,a+timedelta(days=1),24,implicit_calendar_gap=True)
    return panel


def measure(schedule, j, mode):
    slots = range(j+1) if mode == "cumulative" else (j,)
    states = ["unlisted_gap" if k not in schedule.bars else "reported_missing" if schedule.bars[k] is None
              else "explicit_zero" if schedule.bars[k] == 0 else "observed" for k in slots]
    if "unlisted_gap" in states or "reported_missing" in states:
        causes = [x for x in ("unlisted_gap","reported_missing") if x in states]
        return None, "+".join(causes)
    val = sum(schedule.bars[k] for k in slots)
    return val, "explicit_zero" if val==0 else "observed"


def analyze(panel, identity, asof, mode="bar", method="median", lookback=12, minimum=3,
            floor=1, exclude_flagged=True, weekday=False, threshold=Fraction(2), *, only_last=False):
    if any(not TOKEN.fullmatch(v) for v in identity[:3]) or identity[3] not in UNITS:
        raise ValueError("Select an exact feed, symbol, continuity series and unit.")
    if mode not in ("bar","cumulative") or method not in ("median","mean") or not 1 <= minimum <= lookback <= 40 or not 1 <= floor <= (MAX_BASE*24 if identity[3] in UTC_PROFILE else MAX_SLOTS*1_000_000_000) or not 1 <= threshold <= 100:
        raise ValueError("Invalid comparison controls.")
    now = utc_input(asof)
    selected = [(key[-1],s) for key,s in panel.items() if key[:4]==identity]
    targets = [(d,x) for d,x in selected if x.start+timedelta(minutes=x.minutes) <= now <= x.stop]
    if len(targets) != 1:
        raise ValueError("As of must fall between the first completed bar and the declared close of one selected session.")
    day, current = targets[0]
    seconds = int((now-current.start).total_seconds())
    done, elapsed_next = divmod(seconds,current.minutes*60)
    observed_boundary=current.start+timedelta(minutes=done*current.minutes)
    next_boundary=(observed_boundary+timedelta(minutes=current.minutes)) if done<current.slots else None
    position={"state":"session_close" if next_boundary is None else
              "inside_unfinished_slot" if elapsed_next else "completed_boundary",
              "last_completed_utc":utc(observed_boundary),
              "next_scheduled_completion_utc":utc(next_boundary) if next_boundary else None,
              "seconds_elapsed_in_unfinished_slot":elapsed_next if next_boundary else None}
    earlier = sorted([(d,x) for d,x in selected if x.stop<=current.start and d<day],key=lambda t:t[0])
    matched = [(d,x) for d,x in earlier if x.shape()==current.shape() and (not weekday or d.weekday()==day.weekday())]
    recent = matched[-lookback:]
    tz = lookup_zone(current.zone)
    # A same-slot calculation cannot see any later slot from the target or a reference.
    # Timing and gap provenance are still explicit in the audited elapsed prefix.
    def visible_prefix(d,x):
        return [d.isoformat(),utc(x.start),utc(x.stop),x.flagged,x.implicit_calendar_gap,
                sorted((j,v) for j,v in x.bars.items() if j<done)]
    visible = [visible_prefix(d,x) for d,x in recent]
    visible.append(visible_prefix(day,current))
    visible_hash = hashlib.sha256(json.dumps(["q06-elapsed-evidence-v2",identity, current.shape(), asof, visible],
                                separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
    rows = []
    for j in range(done-1 if only_last else 0,done):
        actual, quality = measure(current,j,mode)
        history, omitted = [], []
        for d,x in recent:
            n, reason = measure(x,j,mode)
            key = d.isoformat()
            if x.flagged and exclude_flagged: omitted.append([key,"flagged"])
            elif n is None: omitted.append([key,reason])
            else: history.append([key,n])
        # Retain measured references, but never publish a denominator from a failed quorum.
        b = baseline([n for d,n in history],method) if len(history)>=minimum else None
        status = ("missing_current" if actual is None else "insufficient_history" if b is None
                  else "below_volume_floor" if b < floor else "ok")
        ratio = Fraction(actual)/b if status=="ok" else None
        end = current.start+timedelta(minutes=(j+1)*current.minutes)
        rows.append({"slot":j+1,"bar_end_utc":utc(end),
                     "bar_end_local":end.astimezone(tz).isoformat(), "actual":actual, "quality":quality,
                     "baseline":str(b) if b is not None else None, "eligible":len(history),
                     "history":history,"excluded":omitted, "status":status, "relative":str(ratio) if ratio is not None else None,
                     "relative_decimal":float(ratio) if ratio is not None else None,
                     "above_threshold":ratio>=threshold if ratio is not None else None})
    return {"schema":"q06-forge-replay-2","identity":dict(zip(HEADER[:4],identity)),
            "scope":"One exact declared feed and volume measure. Executed volume is operator-attested; synthetic units are fictional. No cross-venue or trading claim.",
            "calendar_profile":"UTC 24-hour analytical day, not equity open/close" if identity[3] in UTC_PROFILE else "operator-declared venue regular session",
            "unit_scale":100_000_000 if identity[3] in UTC_PROFILE else 1,
            "as_of_utc":asof,"as_of_local":now.astimezone(tz).isoformat(),"target_date":day.isoformat(),
            "zone":current.zone,"open_local":current.opened,"close_local":current.closed,
            "as_of_position":position,
            "bar_minutes":current.minutes,"completed_bars":done,"target_calendar_gap":current.implicit_calendar_gap,
            "window_dates":[d.isoformat() for d,x in recent], "target_flagged":current.flagged,
            "settings":{"mode":mode,"method":method,"lookback":lookback,"minimum_history":minimum,
                        "volume_floor":floor,"exclude_flagged":exclude_flagged,"same_weekday":weekday,"threshold":str(threshold)},
            "visible_window_sha256":visible_hash,
            "fingerprint_scope":"Exact selected identity and scheduled earlier dates, with observations only through the same completed elapsed slot. Not a whole-import hash.",
            "limits":"Session schedules, feed definition, volume basis, continuity breaks and flags are operator assertions; there is no verified exchange calendar, lag/vintage verification or market coverage certificate.",
            "rows":rows}


def export_csv(report):
    output=io.StringIO(newline="")
    fields=("feed","symbol","series","unit","as_of_utc","zone","mode","method","visible_window_sha256",
            "slot","bar_end_utc","bar_end_local","actual","quality","baseline","eligible","status","relative","above_threshold")
    writer=csv.DictWriter(output,fieldnames=fields,lineterminator="\n")
    writer.writeheader()
    for row in report["rows"]:
        common={**report["identity"],**{key:report[key] for key in ("as_of_utc","zone","visible_window_sha256")},
                **{key:report["settings"][key] for key in ("mode","method")}}
        writer.writerow(common | {key:row[key] for key in fields if key in row})
    return output.getvalue()
