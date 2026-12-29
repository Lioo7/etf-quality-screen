# The method on one page

The screen looks for companies that grow, turn that growth into cash, and are not
priced far ahead of it. It reads public financial statements and analyst estimates
and sorts every company into one bucket. Every limit below is fixed in advance.

## The order of the checks

```mermaid
flowchart TD
  A[Company] --> B{Any revenue in the last 12 months?}
  B -- no --> B1[Set aside: pre-revenue]
  B -- yes --> C{Bank, insurer, broker, asset manager or lender?}
  C -- yes --> C1[Set aside: does not apply]
  C -- no --> L{Listed under 12 months ago?}
  L -- yes --> L1[Set aside: recent listing]
  L -- no --> D{Four first checks}
  D -- all clear --> E{Balance sheet and earnings quality}
  D -- only price is too high --> W{Same quality and history checks}
  D -- only the PEG cannot be computed --> N{Same quality and history checks}
  D -- anything else fails --> R[Rejected]
  E -- fail --> R
  E -- clear --> H{Holds up over 3 years?}
  H -- yes --> P[PASS]
  H -- no --> R
  H -- too little history --> I[Set aside: not enough history]
  W -- all clear --> W1[WATCHLIST]
  W -- any fail, or too little history --> R
  N -- no failure --> N1[Set aside: needs data]
  N -- any fail --> R
```

## The four first checks

| Check | Passes when |
| --- | --- |
| Rule of 40 | Revenue growth plus cash margin is 40 or more. |
| Price to sales | Market value divided by yearly revenue is at most half the growth rate. A company growing 30% may trade at up to 15 times sales. |
| PEG | Forward price/earnings divided by expected earnings growth is 2 or less. |
| Stock pay | Stock-based compensation is 15% of revenue or less. |

- **Cash margin** is operating cash flow, minus capital spending, minus stock-based
  compensation, as a share of revenue. Stock pay is treated as a real cost.
- **Growth** is last 12 months against the 12 before. When that cannot be measured, it
  is estimated as the average of the last fiscal year's growth and the latest quarter's.
  When recent quarters are incomplete, every measure uses the last fiscal year instead.
- **PEG** uses the average analyst estimate for this fiscal year and the next one. If
  earnings are expected to shrink, the company is rejected outright and never reaches the
  WATCHLIST, because no price fixes that. If the estimates are missing or distorted by
  one-off items, PEG cannot be computed.

A **profitable** company must pass all four. A **loss-making** company has no PEG, so it
must pass the other three and also have positive cash flow after stock pay and a share
count growing more slowly than revenue. A profitable company that fails PEG cannot use this second route.

## Balance sheet and earnings quality

| Check | What it asks |
| --- | --- |
| Net debt to free cash flow | Could the company repay its debt, net of cash, within 3 years of free cash flow (before stock pay)? |
| Goodwill to assets | Is goodwill from acquisitions at most 40% of total assets? |
| Return on invested capital | Does operating profit reach 10% of the capital employed? **In the standard run this is shown but rejects nothing.** It rejects only in a stricter optional mode. |
| Earnings quality | Over 3 years, did at least 80% of reported profit arrive as cash after capital spending and stock pay? Skipped if the 3 years add up to a loss. |

## Holding up over time

For a profitable company the latest year must reach a Rule of 40 of 40, the three-year
average must reach 30, and it must not have dropped below 25 from a higher year before.
A loss-making company needs positive cash flow after stock pay in each of the last three years, or in
both years if only two are on record.

## The buckets that matter

- **PASS:** every check cleared. Ranked by Rule of 40. This is the shortlist.
- **WATCHLIST:** quality cleared, only the price failed. Shown with the price at which
  it would pass on today's estimates. That price is arithmetic, not a price target.
- **REJECTED:** at least one check failed.

A company whose figures cannot be found is listed as such. Missing numbers are not
guessed. A few lines missing from a published statement (stock pay, goodwill, debt) are
read as zero and reported.

## Warnings that never change a verdict

- **Cyclical:** gross margin varied widely over 3 years (a standard deviation of 5
  points or more), so today's profits
  may be near a peak and the stock may only look cheap.
- **PEG cushion:** how far next year's estimate can fall before PEG exceeds 2. The report
  also shows PEG at the lowest and highest analyst, and flags a very low tax rate, rising
  stock pay and receivables growing faster than sales.
- **Concentration:** how many passing companies share a sector or industry.

## What the screen never claims

- It is not investment advice and it gives no buy or sell calls or price targets.
- It is not backtested. There is no evidence yet that passing companies do better than
  the index or than rejected ones.
- It does not judge management, competition, customers or industry outlook.
- A pass is a reason to start research, not to end it.
