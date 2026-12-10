# Relative Volume Measurement Lab

I wanted a useful volume comparison that did not erase market-clock differences or quietly fill missing observations.

## Demonstration

Requires Python 3.10 or later and a local browser. No accounts, services, or
third-party packages are required.

    python3 -B forge_app.py --port 0

Open the printed loopback URL. Run the default same-time fictional session example. The source shows 205 fictional units against a median of 102.5 (2×), then an explicit zero and a missing bar. The example contains no licensed volume series.

Stop the local server with Ctrl+C.

## Make the denominator prove it is comparable

**Data flow.** Schedule and feed profile → normalize date and bar-end timestamp → restrict to completed eligible same-time slots → select earlier matching sessions → calculate mean or median baseline → output value, missing/quality state, and ratio only when eligible. In cumulative mode, a missing prefix cannot be treated as zero.

**Decision and evidence.** Here 205 divided by the median of 95 and 110 is exactly 2×. A measured zero against a valid positive denominator is a real 0×; a missing bar cannot produce either. That separation matters around shortened sessions and daylight-saving transitions. A median resists individual outliers, while a mean reflects them; both depend on a comparable cohort and a minimum amount of eligible history.

**Sources, limits and next test.** Separate historical evaluations covered 111 AAPL, 111 SPY and 109 IBM eligible slots; the licensed rows are not distributed. Future checks should preserve feed and tick/calendar version identities while comparing short-session and shifted-regime behavior. There is no live feed or return inference.

**Reproduce the screened snapshot.** Run `python3 -B forge_app.py --port 0` with Python and IANA timezone data, open the printed loopback URL, select the same-time fictional replay and inspect 2×, real zero, and missing side by side. Stop with Ctrl+C. Keep the bundled fixture if an authorized source is unavailable.

## Checkout map

- [forge_app.py](forge_app.py)

## Visual evidence

No screenshot is bundled with this review snapshot. The professional case study retains the existing labeled visual evidence.

[Professional case study](https://app.notion.com/p/43298b9d180981e288cff68308ca4b2a)

## Sources and redistribution

Private review snapshot; no public distribution license is granted here.
