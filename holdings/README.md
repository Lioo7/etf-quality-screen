# Holdings drop zone

Holdings CSVs live here (git-ignored `*.csv`). `--universe qqq` and `--universe arkk`
read `holdings/<etf>-holdings.csv` and keep it fresh on their own (#8, D26).
`--holdings PATH` screens any other issuer file.

## Auto-refresh (`--universe qqq|arkk`)

- **Age** = the file's own as-of date column. If the file has no date column, its
  modification time is used. Today's date is never used.
- **Missing, or older than `--max-holdings-age` (default 14 days)** → the file is
  downloaded and validated:
  - it must parse;
  - the ticker count must be in range;
  - the as-of date must be within the max age.
- **On success**, the new file is written atomically and the old one is kept as
  `<etf>-holdings.csv.bak`. The run prints `refreshed from <url>, as-of <date>`.
- **Any failure** (HTTP error, schema change, count out of range, stale date) exits
  non-zero with the manual steps below. It never falls back to an old list silently.
  `--allow-stale` accepts the old file, or the bundled static list, and marks the
  run STALE (Source line and export header).

| Universe | Source | Label shown | Tickers |
|---|---|---|---|
| `qqq`, first | `https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/QQQ/holdings/fund?idType=ticker&productType=ETF` (JSON; `effectiveBusinessDate` is the as-of; checked 2026-12-28) | `Invesco QQQ holdings (invesco.com, as-of <date>)` | 90–110 |
| `qqq`, if that fails | `https://api.nasdaq.com/api/quote/list-type/nasdaq100` (JSON; `data.date` is the as-of) | `Nasdaq-100 index constituents (Nasdaq API, as-of <date>)` | 90–110 |
| `arkk` | `https://assets.ark-funds.com/fund-documents/funds-etf-csv/ARK_INNOVATION_ETF_ARKK_HOLDINGS.csv` | `ARK ARKK holdings CSV (ark-funds.com), as-of <date>` | 20–70 |
| `spy` | Wikipedia S&P 500 list, live fetch (no file here) | `Wikipedia (live fetch; page freshness not verified)` | 495–510 |
| `mid` / `sp400` | Wikipedia S&P 400 list, live fetch (no file here) | `Wikipedia (live fetch; page freshness not verified)` | 395–410 |

**QQQ uses Invesco's file first (#89, D28).** The file also holds cash and a future,
some with ticker-like symbols (`USD`), so rows are kept by security type. A type the
tool doesn't know fails the source instead of being guessed. The Nasdaq index list is
the second source: QQQ fully replicates the Nasdaq-100, so it is the right set, and it
is labelled as the index list. Since December 2026 `api.nasdaq.com` drops scripted
requests without an answer, so expect a 30-second wait before that failure. Both
endpoints are public but undocumented. When both fail, the run fails loudly.

ARK and Nasdaq get a browser-style User-Agent; Invesco and Wikipedia get the project's
own.

**SPY, possible future source:** SSGA publishes an official daily SPY holdings file
(xlsx) on ssga.com. It isn't used yet.

## Manual download (when a refresh fails)

1. **QQQ:** open either `qqq` URL above in a browser and save the page as
   `holdings/qqq-holdings.csv`, JSON and all. The next run checks it like a download
   and converts it. A CSV with the columns `Date,Fund,Name,Ticker` works too.
   **ARKK:** download the CSV from the URL above, saved as `holdings/arkk-holdings.csv`.
2. Rerun. A file without a date column is aged by its modification time.

## Regenerate the QQQ example

```bash
.venv/bin/python -m etf_screen.cli --universe qqq \
  --consistency-years 3 --sector-context \
  --export md --out examples/qqq-$(date +%F).md
```

The loader finds the ticker column by name and tolerates preamble/footer rows —
see `etf_screen.constituents.holdings_from_csv`.
