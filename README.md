# Relative Volume Measurement Lab

**Twice the usual volume, zero volume and no reading belong in three different cells.**

In the fictional replay, two earlier sessions recorded 95 and 110 units at the same time of day. Their median is 102.5. The current 205 units therefore measure exactly 2×. A recorded zero yields 0×. A missing bar leaves the ratio undefined.

Inspect the session clock before changing the reference period. A shortened session can remove a comparison slot altogether. The ratio describes volume and carries no prediction about price.

## Run the example

Requires Python 3.10 or later and a local browser. No accounts, services, or
third-party packages are required.

    python3 -B forge_app.py --port 0

Open the printed loopback URL. Run the default same-time fictional session example. The source shows 205 fictional units against a median of 102.5 (2×), then an explicit zero and a missing bar. The example contains no licensed volume series.

Stop the local server with Ctrl+C.

## What enters the denominator

Use Python with IANA time zone data. The schedule and feed profile determine which bars were complete at the cutoff. Only earlier, eligible sessions at a matching time enter the reference set. Compare the median with the mean to see how an unusual observation changes the baseline. In cumulative mode, a gap in the earlier bars can invalidate the whole comparison.

A separate historical evaluation covered 111 eligible AAPL slots, 111 SPY slots and 109 IBM slots. The licensed rows remain outside this checkout. The fictional fixture is sufficient to check the arithmetic.

## Check the calculations

From the repository root, run the local tests.

    python3 -B -m unittest discover
