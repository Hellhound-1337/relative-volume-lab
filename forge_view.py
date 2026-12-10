"""Server-rendered Q06 research workbench presentation."""
from html import escape
from fractions import Fraction

DEFAULT = {"source":"demo","csv":"","feed":"SYNTH-ET","symbol":"DEMO-A","series":"v1",
           "unit":"fictional_units","asof":"2024-03-12T15:02:00Z","mode":"bar","method":"median",
           "lookback":"10","minimum":"2","floor":"1","flags":"exclude","weekday":"all","threshold":"2","days":"8"}
STYLE = """
:root{color-scheme:dark;--paper:#10283a;--ink:#eff8fc;--dim:#bbd1da;--line:#426075;--accent:#80e4b7}
*{box-sizing:border-box}body{background:#091823;color:var(--ink);font:1rem/1.5 system-ui,sans-serif;margin:0}
header{border-bottom:1px solid var(--line);background:#102335}main,.head{max-width:73rem;margin:auto;padding:1.4rem}
h1,h2,p{margin-top:0}h1{font-size:clamp(1.8rem,5vw,3.05rem);letter-spacing:-.04em;margin-bottom:.35rem}
h2{font-size:1.35rem}p,small{color:var(--dim)}a{color:var(--accent)}.kicker{color:var(--accent);font-weight:800;letter-spacing:.12em}
.panel{padding:1.2rem;border:1px solid var(--line);border-radius:.8rem;background:var(--paper);margin-bottom:1rem;min-width:0;overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,12.4rem),1fr));gap:.8rem}
label{display:block;font-weight:700;margin-top:.25rem}label,small{width:100%}small{display:block;margin-bottom:.3rem}
input,select,textarea,button{font:inherit;background:#0a1b28;color:var(--ink);padding:.5rem;border:1px solid #6a879a;border-radius:.35rem}
input,select,textarea{width:100%;min-height:2.65rem}textarea{resize:vertical;font-family:monospace}
button{margin:.85rem .35rem .25rem 0;cursor:pointer;font-weight:700;border-color:var(--accent);padding:.5rem .7rem}button.primary{background:var(--accent);color:#0b2119}
:focus-visible{outline:3px solid #ffd474;outline-offset:3px}
.scroll{max-width:100%;overflow:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;text-align:right}
th,td{border-bottom:1px solid var(--line);padding:.35rem .6rem;white-space:nowrap}th:first-child{text-align:left}
caption{text-align:left;padding:.4rem;color:var(--dim);font-weight:650}
summary{cursor:pointer;font-weight:700;margin:.55rem 0}.error{background:#44222a;border-left:4px solid #ff9c87;color:#ffded6;padding:.7rem}
.flag{border:1px solid #eac965;background:#302a17;color:#ffeaa2;padding:.1rem .35rem;font-weight:700}
.meta{margin:.3rem 0 .8rem}.skip{position:absolute;transform:translateY(-150%)}.skip:focus{position:static;transform:none}
svg{width:100%;height:auto;display:block}.vol{fill:var(--accent)}.missing{fill:#eac965}code{overflow-wrap:anywhere}
@media(max-width:34rem){main,.head{padding:.85rem}.panel{padding:.75rem}}
"""


def form(fields=None, result=None, error=""):
    fields={**DEFAULT,**(fields or {})}
    values={key:escape(value,quote=True) for key,value in fields.items()}
    def select(name, label, options):
        choices = "".join(f'<option value="{v}"{" selected" if fields[name]==v else ""}>{text}</option>' for v,text in options)
        return f'<div><label for="{name}">{label}</label><select id="{name}" name="{name}">{choices}</select></div>'
    def field(name,label,tip=""):
        inputs = f'<input id="{name}" name="{name}" value="{values[name]}" maxlength="40" required'
        return f'<div><label for="{name}">{label}</label>'+ (f'<small id="{name}-tip">{tip}</small>{inputs} aria-describedby="{name}-tip"></div>' if tip else f'{inputs}></div>')
    selectors = [
        select("source","Data", [("demo","Original fictional equity-shaped feed"),("demo_utc","Fictional continuous UTC profile"),("operator","Authorized local volume CSV"),("archive","Private registered archive"),("archive_previous","Previous private archive")]),
        field("feed","Feed ID"), field("symbol","Symbol"), field("series","Continuity ID"),
        select("unit","Volume basis",[("fictional_units","Fictional units"),("executed_shares","Executed shares · source-declared"),("fictional_base_e8","Fictional base asset × 10⁸"),("executed_base_e8","Executed base asset × 10⁸")]),
        field("asof","As of (UTC)","YYYY-MM-DDTHH:MM:SSZ · completed bars only"),
        select("mode","Measurement",[("bar","Per bar"),("cumulative","Cumulative, from open")]),
        select("method","Baseline",[("median","Median"),("mean","Mean")]),
        field("lookback","Lookback sessions"),
        field("minimum","Minimum eligible sessions"),field("floor","Minimum baseline volume"),
        field("threshold","Descriptive threshold ×"), field("days","Sessions to compare","Rolling comparison only · 2–24 sessions"),
        select("flags","Flagged history",[("exclude","Exclude"),("include","Include")]),
        select("weekday","Session weekday",[("all","All comparable"),("same","Match target weekday")]),
    ]
    note=f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    analysis=(render_rolling(result) if result.get("schema")=="q06-rolling-volume-1" else render_report(result)) if result else '<section class="panel"><h2>Ready for replay</h2><p>Run the bundled example or import a local file to examine a declared feed and as-of time.</p></section>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Relative Volume Workbench | Q06</title>
<script defer src="/local-csv.js"></script><style>{STYLE}</style></head>
<body><a class="skip" href="#main">Skip to workspace</a><header><div class="head"><div class="kicker">Q06 · QUANTITATIVE RESEARCH</div>
<h1>Relative Volume Workbench</h1><p>Compare completed intraday bars with the same part of earlier sessions on one declared feed.</p><nav aria-label="Sections"><a href="#controls">Controls</a> · <a href="#analysis">Results</a> · <a href="/sample.csv">Download fictional sample CSV</a> · <a href="/utc-example">Fictional UTC example</a> · <a href="/archive">Private archive</a> · <a href="/archive-previous">Previous archive</a></nav></div></header>
<main id="main"><section class="panel" id="controls"><h2>1 · Choose an as-of replay</h2>{note}
<form method="post" action="/run" autocomplete="off"><div class="grid">{''.join(selectors)}</div>
<details{' open' if fields['source']=='operator' else ''}><summary>Import a local CSV</summary><label for="file">Choose authorized CSV</label>
<input type="file" accept=".csv,text/csv" id="file" aria-describedby="load-state"><small id="load-state" role="status">Or paste CSV below. Use headers and units from the sample CSV; no account identifiers.</small>
<label for="csv">CSV text</label><textarea id="csv" name="csv" rows="6" maxlength="128000">{values['csv']}</textarea></details>
<button class="primary">Run replay</button><button formaction="/range#analysis">Compare rolling sessions</button>{'<p>External export disabled for registered private files.</p>' if fields['source'] in ('archive','archive_previous') else '<button formaction="/result.csv">Export CSV</button><button formaction="/result.json">Export JSON</button><button formaction="/range.json">Export rolling JSON</button>'}
<p>No live feed, accounts, orders or advice. Your browser sends submitted text only to the local process; it does not persist uploads.</p></form></section>
<div id="analysis" tabindex="-1">{analysis}</div></main></body></html>
"""


def archive_notice(kind,error):
    label='Previous private archive' if kind=='archive_previous' else 'Private archive'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{label} | Q06</title><style>{STYLE}</style><main><section class="panel"><h1>{label} unavailable</h1>
<p class="error" role="alert">{escape(error)}</p><p>No replay or substituted source was displayed. The local archive was not replaced.</p>
<p><a href="/">Return to workbench</a> · <a href="/utc-example">Open explicitly fictional UTC example</a></p></section></main></html>"""


def render_report(r):
    def show(v):return "Not available" if v is None else str(v)
    rows=r["rows"]
    compress=(len(rows)>50)
    plotted=rows if not compress else rows[-50:]
    maxratio=max([1]+[x['relative_decimal'] for x in plotted if x['relative_decimal'] is not None])
    w=580/len(plotted)
    ybase=116
    one=ybase-100/maxratio
    marks=[]
    for i,row in enumerate(plotted):
        x=15+i*w
        v=row["relative_decimal"]
        if v is None:
            marks.append(f'<path class="missing" d="M{x:.3f} 119l3 5-6 0Z"/>')
        else:
            bar=100*v/maxratio
            height=max(.9,bar)
            marks.append(f'<rect class="vol" x="{x:.3f}" y="{ybase-height:.3f}" width="{.77*w:.3f}" height="{height:.3f}"/>')
    bars=f'<svg viewBox="0 0 600 135" role="img" aria-label="Relative-volume ratio by completed bar, table alternative below"><path d="M10 {one:.3f}H598" stroke="#e8d595" stroke-dasharray="4 4"/><path d="M10 116H598" stroke="#6d8e9f"/>{"".join(marks)}</svg>'
    headers=("Local bar end","UTC bar end","Measured","Input quality","Matched baseline","Eligible","Relative ×","Analysis status")
    heads="".join(f'<th scope="col">{name}</th>' for name in headers)
    table=[]
    for row in rows:
        rel="—" if row["relative"] is None else f'{row["relative_decimal"]:.4f}×'
        if row["above_threshold"]: rel=f'<span class="flag">{rel} · threshold</span>'
        label=row["quality"].replace("_"," ").replace("+"," and ")
        minimum=r["settings"]["minimum_history"]
        qualified=show(row["baseline"]) if row["eligible"]>=minimum else "Withheld: insufficient references"
        vals=(row["bar_end_utc"],show(row["actual"]),label,qualified,f'{row["eligible"]} of {minimum} required')
        table.append(f'<tr><th scope="row">{escape(row["bar_end_local"])}</th>'+''.join(f'<td>{escape(str(v))}</td>' for v in vals)+f'<td>{rel}</td><td>{escape(row["status"].replace("_"," "))}</td></tr>')
    data=r.get('source_provenance',{})
    availability=data.get('availability',{})
    av=(', '.join(f'{escape(k.replace("_"," "))}: {x}' for k,x in availability.items()))
    provenance=f'<p>{escape(data.get("archive_label",""))} · {escape(data.get("scope",""))}.</p><p>{av}</p>' if data else ''
    if data.get('raw_sha256'):
        provenance+=f'<p>Local archive raw CSV SHA-256 <code>{escape(data["raw_sha256"])}</code> · manifest SHA-256 <code>{escape(data["manifest_sha256"])}</code>. Provider rights and session definitions are operator attestations, not third-party verification.</p>'
        latest=escape(data["latest_asof"]); measured=escape(data["latest_measured_bar_utc"])
        status='reported missing; no ratio for that record' if data['latest_record_quality']=='reported_missing' else 'measured'
        provenance+=f'<p>Last completed archive record: {latest} ({status}). Last measured completed bar: {measured}. The default archive replay ends at the last recorded bar, not at assumed future availability.</p>'
    position=r["as_of_position"]
    if position["state"]=="session_close":
        timing="The as-of reaches the declared close. No later slot belongs to this session."
    elif position["state"]=="inside_unfinished_slot":
        timing=(f'As-of is {position["seconds_elapsed_in_unfinished_slot"]} seconds into the unfinished slot due '
                f'{position["next_scheduled_completion_utc"]}. It is excluded from both target and reference evidence.')
    else:
        timing=(f'As-of is on a completed boundary. Next scheduled completion '
                f'{position["next_scheduled_completion_utc"]}; no next-slot evidence is included.')
    return f"""<section class="panel"><h2>2 · Inspect relative volume</h2>
{provenance}<p>Calendar: {escape(r["calendar_profile"])}. Volume scale: {r["unit_scale"]:,} integer units per base unit.</p>
<p class="meta"><strong>{escape(r["identity"]["feed"])} / {escape(r["identity"]["symbol"])} / {escape(r["identity"]["series"])}</strong> · {escape(r["identity"]["unit"].replace("_"," "))} · {escape(r["settings"]["mode"])} vs {escape(r["settings"]["method"])}</p>
<p>{escape(r["zone"])} · {r["open_local"]}–{r["close_local"]} local · as of {escape(r["as_of_local"])} · {r["completed_bars"]} completed · {len(r["window_dates"])} same-shape prior sessions in window</p>
<p id="elapsed-position">{escape(timing)}</p>
{bars}
<p>Dashed line: 1×. Yellow marks: ratio not available; a flat green mark is an actual zero. {'Chart shows the last 50 completed bars; table shows all.' if compress else 'Chart and table show all completed bars.'}</p>
<div class="scroll" tabindex="0" role="region" aria-labelledby="replay-table"><table><caption id="replay-table">Measured volume, source quality and relative ratio</caption>
<thead><tr>{heads}</tr></thead><tbody>{''.join(table)}</tbody></table></div>
<p>Reference-window dates: {escape(', '.join(r["window_dates"]) or "None in this import")}. A numeric baseline needs the minimum count of measured eligible references for that slot; missing or excluded rows are not replaced by older dates. {"Private archive exports are disabled." if data.get("raw_sha256") else "Full exclusions and exact fractions are in JSON."}</p>
<details><summary>Provenance and limits</summary><p>{escape(r["limits"])}</p><p>Window fingerprint: <code>{r["visible_window_sha256"]}</code></p></details></section>"""


def render_rolling(r):
    e=lambda q:escape(str(q),quote=True)
    rows=[]
    for x in r["rows"]:
        u=lambda k:'—' if x.get(k) is None else e(x[k])
        rows.append(f'<tr><th scope="row">{u("date")}</th><td>{u("bar_end_local")}</td>'
                    f'<td>{u("actual")}</td><td>{u("baseline")}</td><td>{u("relative")}</td>'
                    f'<td>{u("eligible")}</td><td>{u("status")}</td>'
                    f'<td>{u("uncertainty_support")}</td><td>{u("quality")}</td></tr>')
    titles=('Recorded local date','Completed local time','Observed units','Baseline','Relative ×',
            'Measured references','State','Support level','Observation quality')
    head=''.join(f'<th scope="col">{e(x)}</th>' for x in titles)
    identity=' · '.join(map(e,r["identity"].values()))
    raw=[float(Fraction(x["relative"])) if x["relative"] is not None else None for x in r["rows"]]
    bar=24
    maxv=max([1,*[v for v in raw if v is not None]])
    width=max(300,bar*len(raw)+40)
    shapes=[]
    for i,v in enumerate(raw):
        a=22+i*bar
        if v is None:
            shapes.append(f'<circle class="missing" cx="{a+7}" cy="119" r="3"/>')
        else:
            h=round(v/maxv*90)
            shapes.append(f'<rect class="vol" x="{a}" y="{119-max(h,1)}" width="15" height="{max(h,1)}"/>')
    label=e("Same-slot relative volume ordered by date. Gold dots are unavailable. Exact values in the following table.")
    chart=f'<svg viewBox="0 0 {width} 125" role="img" aria-label="{label}">{"".join(shapes)}</svg>'
    archive=r.get("source_provenance",{})
    source=(f'<p>{e(archive.get("archive_label",""))} · {e(archive.get("provenance_note",""))}</p>' if archive else '')

    return (f'<section class="panel"><h2>Same-slot rolling comparison</h2><p>{identity}</p>{source}'
            f'<p>Completed slot {r["compare_slot"]} through {e(r["as_of_utc"])}. {e(r["scope"])}</p>'
            f'<p>Support is a count, not a calibrated probability. An absent or zero denominator never becomes a signal.</p>{chart}'
            f'<div class="scroll" tabindex="0" role="region" aria-labelledby="range-table"><table>'
            f'<caption id="range-table">Comparable days and explicit unavailable states</caption><thead><tr>{head}'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p>Visible range fingerprint: <code>{e(r["visible_range_sha256"])}</code></p></section>')
