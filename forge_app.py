"""Launch a loopback-only browser workspace or run a local CSV replay at the CLI."""
import argparse
import hmac
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
from urllib.parse import parse_qs

import forge_replay as replay
import research_sources as sources
import volume_range
from forge_view import DEFAULT, archive_notice, form

ROOT=Path(__file__).resolve().parent
CSP="default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"


def checked(fields,state=None, *, rolling=False):
    kind=fields["source"]
    if kind not in ("demo","demo_utc","operator","archive","archive_previous"):
        raise ValueError("Unknown data source.")
    if kind!="operator" and fields["csv"].strip():
        raise ValueError("Switch to Authorized local volume CSV or clear the pasted content.")
    provenance=None
    if kind in ("archive","archive_previous"):
        if state is None:
            raise ValueError("No verified archive configured. Use the fictional examples or register authorized local files.")
        raw,provenance=sources.load(state,kind=="archive_previous")
        if replay.utc_input(fields["asof"])>replay.utc_input(provenance["latest_asof"]):
            raise ValueError("As-of time is beyond the last reported completed record in this private archive. Earlier gaps can be explored without extrapolating this source.")
    elif kind=="demo":
        raw=replay.FIXTURE.read_bytes()
    elif kind=="demo_utc":
        raw=sources.fixture()
        provenance={"archive_label":"Authored fictional crypto-calendar units", "source_verified":False,
                    "scope":"Fixture only; no real venue, asset, price or market volume.", "availability":sources.counts(replay.parse(raw))}
    else:
        raw=fields["csv"].encode("utf-8")
    result=evaluate(raw,fields,rolling=rolling)
    result["input_type"]={"demo":"bundled_fictional","demo_utc":"fictional_utc_24h",
                          "operator":"operator_local_csv","archive":"operator_private_archive",
                          "archive_previous":"operator_private_previous"}[kind]
    if provenance:
        result["source_provenance"]=provenance
    return result


def chosen(kind,state=None):
    if kind=='demo_utc':
        return {**DEFAULT,**dict(zip(replay.HEADER[:4],sources.FIX_ID)),'source':kind,
                'asof':sources.FIX_ASOF,'lookback':'3','minimum':'2'}
    if kind in ('archive','archive_previous'):
        if state is None:raise sources.ArchiveUnavailable('No private state directory is configured for this launch.')
        _,meta=sources.load(state,kind=='archive_previous')
        return {**DEFAULT,**dict(zip(replay.HEADER[:4],meta['identity'])),'source':kind,'asof':meta['latest_asof']}
    return DEFAULT

def evaluate(raw, fields, *, rolling=False):
    f=fields
    if f["flags"] not in ("include","exclude") or f["weekday"] not in ("same","all"):
        raise ValueError("Unknown flags or weekday option.")
    threshold=f["threshold"]
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})?",threshold,re.ASCII):
        raise ValueError("Descriptive threshold requires a decimal from 1 through 100.")
    params=(replay.parse(raw),tuple(f[k] for k in replay.HEADER[:4]),f["asof"],
       f["mode"],f["method"],replay.int_value(f["lookback"],1,40,"Lookback"),
       replay.int_value(f["minimum"],1,40,"Minimum history"),
       replay.int_value(f["floor"],1,replay.MAX_BASE*24 if f["unit"] in replay.UTC_PROFILE else replay.MAX_SLOTS*1_000_000_000,"Minimum baseline"),
       f["flags"]=="exclude",f["weekday"]=="same",Fraction(threshold))
    if rolling:
        count=replay.int_value(f.get("days","8"),2,24,"Rolling sessions")
        return volume_range.compare(*params,count=count)
    return replay.analyze(*params)


def json_text(payload): return json.dumps(payload,indent=2,allow_nan=False)+"\n"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(6)
    def log_message(self, *_): pass
    def reply(self,status,text,mime="text/html; charset=utf-8",name=None):
        b=text.encode("utf-8")
        self.send_response(status)
        for k,v in {"Content-Type":mime,"Content-Length":str(len(b)),
                    "Cache-Control":"no-store","Referrer-Policy":"same-origin",
                    "Content-Security-Policy":CSP,"X-Content-Type-Options":"nosniff"}.items():
            self.send_header(k,v)
        if name: self.send_header("Content-Disposition",f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(b)
    def allowed(self):
        host=f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host")!=[host] or (self.headers.get_all("Origin") or []) not in ([],[f"http://{host}"]) or (
                self.headers.get("Sec-Fetch-Site")=="cross-site"):
            self.reply(403,form(error="Use the exact localhost address shown in your terminal."))
            return False
        return True
    def do_GET(self):
        if not self.allowed(): return
        if self.path=="/":
            self.reply(200,form())
        elif self.path in ("/utc-example","/archive","/archive-previous"):
            kind={"/utc-example":"demo_utc","/archive":"archive","/archive-previous":"archive_previous"}[self.path]
            try:
                fields=chosen(kind,self.server.archive_state)
                self.reply(200,form(fields,checked(fields,self.server.archive_state)))
            except sources.ArchiveUnavailable as exc:
                self.reply(404,archive_notice(kind,str(exc)))
            except (ValueError,TypeError,KeyError,OSError):
                self.reply(422,archive_notice(kind,"Local source integrity, schema or replay controls failed validation; no other cache was substituted.") if kind.startswith("archive")
                           else form(error="The fictional UTC fixture could not be opened."))
        elif self.path=="/local-csv.js":
            self.reply(200,(ROOT/"forge_local_csv.js").read_text(), "text/javascript; charset=utf-8")
        elif self.path=="/sample.csv":
            self.reply(200,replay.FIXTURE.read_text(),"text/csv; charset=utf-8","q06-fictional-sample.csv")
        else: self.reply(404,form(error="No such workspace page."))
    def do_POST(self):
        if not self.allowed(): return
        if self.path not in ("/run","/result.csv","/result.json","/range","/range.json"):
            self.reply(404,form(error="No such workspace action."));return
        size=self.headers.get_all("Content-Length") or []
        if self.headers.get_content_type()!="application/x-www-form-urlencoded" or (
                any(self.headers.get(x) for x in ("Content-Encoding","Transfer-Encoding"))):
            self.reply(415,form(error="Submit the local workspace form."));return
        if len(size)!=1 or not re.fullmatch(r"[0-9]{1,7}", size[0],re.ASCII):
            self.reply(400,form(error="Invalid request size."));return
        if int(size[0])>replay.MAX_BYTES*3+4096:
            self.reply(413,form(error="Form input exceeds the local limit."));return
        try:
            raw=self.rfile.read(int(size[0]))
            if len(raw)!=int(size[0]): raise ValueError("Incomplete request.")
            params=parse_qs(raw.decode("ascii"),keep_blank_values=True,
                           max_num_fields=len(DEFAULT),strict_parsing=True,errors="strict")
            if frozenset(params) not in (frozenset(DEFAULT),frozenset(DEFAULT)-{"days"}) or any(len(x)!=1 for x in params.values()):
                raise ValueError("Missing or repeated values.")
            fields={**DEFAULT,**{k:v[0] for k,v in params.items()}}
        except (ValueError,UnicodeError):
            self.reply(400,form(error="Invalid form fields."));return
        except OSError: return
        if any(len(v)>40 for k,v in fields.items() if k!="csv") or len(fields["csv"].encode("utf-8"))>replay.MAX_BYTES:
            self.reply(413,form(error="Input exceeds the local limit."));return
        if self.path in ("/result.csv","/result.json","/range.json") and fields["source"] in ("archive","archive_previous"):
            self.reply(403,form(fields,error="Export is disabled for this private archive. Verify any external redistribution rights separately."))
            return
        try: result=checked(fields,self.server.archive_state,rolling=self.path in ("/range","/range.json"))
        except ValueError as e:
            self.reply(422,form(fields,error=str(e)));return
        except (OSError,ArithmeticError):
            self.reply(500,form(error="Replay unavailable. No result was exported."));return
        if self.path=="/range.json":
            self.reply(200,json_text(result),"application/json; charset=utf-8","q06-rolling-relative-volume.json")
        elif self.path=="/result.json":
            self.reply(200,json_text(result),"application/json; charset=utf-8","q06-relative-volume.json")
        elif self.path=="/result.csv":
            self.reply(200,replay.export_csv(result),"text/csv; charset=utf-8","q06-relative-volume.csv")
        else:
            self.reply(200,form(fields,result))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8769)
    parser.add_argument("--input",type=Path,help="bounded local operator-format CSV; omit for browser")
    parser.add_argument("--format",choices=("json","csv"),default="json")
    parser.add_argument("--state-dir",type=Path,help="Private local archive cache; no network provider")
    parser.add_argument("--register-archive",action="store_true",help="Validate authorized local CSV and provenance manifest")
    parser.add_argument("--archive-status",action="store_true",help="Show source availability and schema verification without exporting bars")
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--expect-archive-sha256",help="Frozen CSV hash when checking archive status")
    parser.add_argument("--expect-manifest-sha256",help="Frozen manifest hash when checking archive status")
    parser.add_argument("--source",choices=("demo","demo_utc","operator","archive","archive_previous"))
    for field in DEFAULT:
        if field not in ("source","csv"):
            parser.add_argument("--"+field)
    args=parser.parse_args()
    expected=(args.expect_archive_sha256,args.expect_manifest_sha256)
    if any(v is not None for v in expected) and (not args.archive_status or
            any(not v or not re.fullmatch(r"[0-9a-f]{64}",v) for v in expected)):
        parser.error("Give both exact lowercase SHA-256 values with --archive-status.")
    if args.register_archive or args.archive_status:
        try:
            if args.state_dir is None or args.register_archive and args.archive_status:
                raise ValueError("Choose one archive action with a private --state-dir.")
            if args.register_archive:
                if args.input is None or args.manifest is None:
                    raise ValueError("Supply an authorized CSV and source manifest.")
                data=sources.install(args.state_dir,sources.bounded(args.input,replay.MAX_BYTES),sources.bounded(args.manifest,4096))
            else:
                _,data=sources.load(args.state_dir)
                if expected[0] is not None:
                    if not all(hmac.compare_digest(data[k],v) for k,v in zip(("raw_sha256","manifest_sha256"),expected)):
                        raise ValueError("Registered archive and manifest no longer match the expected exact fingerprints.")
                    data={**data,"expected_fingerprints_match":True}
            print(json_text(data),end="")
        except (ValueError,TypeError,KeyError,OSError) as ex:
            parser.error(str(ex))
        return
    if args.source and not args.input:
        try:
            if args.source in ("archive","archive_previous"):
                raise ValueError("For private archive evaluation use the localhost workspace; command-line export is disabled.")
            if args.source=="operator":
                raise ValueError("Operator replay requires --input.")
            fields={**chosen(args.source,args.state_dir),**{k:v for k,v in vars(args).items() if k in DEFAULT and v is not None}}
            doc=checked(fields,args.state_dir)
            print(replay.export_csv(doc) if args.format=="csv" else json_text(doc),end="")
        except (ValueError,TypeError,KeyError,OSError) as ex:
            parser.error(str(ex))
        return
    if args.input:
        try:
            if not args.input.is_file() or args.input.is_symlink(): raise ValueError("Use a regular local CSV.")
            with args.input.open("rb") as f: raw=f.read(replay.MAX_BYTES+1)
            doc=evaluate(raw,{**DEFAULT,**{k:v for k,v in vars(args).items() if k in DEFAULT and v is not None}})
            doc["input_type"]="operator_local_csv"
            print(replay.export_csv(doc) if args.format=="csv" else json_text(doc),end="")
        except (ValueError,OSError) as ex:
            parser.error(str(ex))
        return
    if not 0<=args.port<=65535: parser.error("Port outside 0–65535.")
    with HTTPServer(("127.0.0.1",args.port),Handler) as server:
        server.archive_state=args.state_dir
        print(f"Open http://127.0.0.1:{server.server_port}/ (Ctrl+C stops)",flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass


if __name__=="__main__":main()
