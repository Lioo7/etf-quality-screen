# Research basis

The evidence behind methodology and roadmap decisions, and where each item is used. Add an
entry when new research shapes a decision.

| Finding | Source | Used in |
|---|---|---|
| The best-performing ~4% of US stocks explain the market's net wealth creation since 1926; most stocks' lifetime returns trail one-month T-bills. | Bessembinder, "Do stocks outperform Treasury bills?", J. Financial Economics 129(3), 2018 | Hold enough names in the sleeve and let winners run (D12, #32) |
| Most active large-cap US funds trail the S&P 500 (79% in 2025), more so over long horizons. | S&P Dow Jones Indices, SPIVA U.S. Scorecards | Benchmark the picks against QQQ (#21) |
| Gross profitability predicts returns about as well as value metrics; high-quality stocks earn high risk-adjusted returns. | Novy-Marx, J. Financial Economics 2013; Asness, Frazzini & Pedersen, "Quality Minus Junk", Review of Accounting Studies 24(1), 2019 | Supports the quality screen; #37 |
| The size premium largely reappears once low-quality ("junk") stocks are controlled for, so a quality screen matters more outside large caps. | Asness, Frazzini, Israel, Moskowitz & Pedersen, "Size Matters, If You Control Your Junk", J. Financial Economics 129(3), 2018 | S&P 400 universe (#47) |
| Across countries, long-run GDP growth and stock returns are not positively correlated; the price paid matters. | Ritter, "Economic growth and equity returns", Pacific-Basin Finance Journal 13, 2005 | No macro forecasting (D11) |
| Leading stock pickers (Lynch, Buffett) dismiss macro forecasting for stock selection. | Lynch interviews and speeches; Berkshire letters | D11 |
| Geopolitical risk lowers investment and stock prices, more in exposed industries. | Caldara & Iacoviello, "Measuring Geopolitical Risk", American Economic Review 112(4), 2022 | Structural exposures in #25; events in #31 |
| LLM-scored headlines predict next-day returns, more in small stocks and after bad news: a short-horizon signal. | Lopez-Lira & Tang, "Can ChatGPT Forecast Stock Price Movements?", arXiv 2304.07619 | Not used as a signal (D11) |
| LLM general knowledge about a named company can distort its analysis ("distraction effect"); anonymizing measures it. | Glasserman & Lin, arXiv 2309.17322, 2023 | Blind-vs-named experiment (#30) |
| Changes in 10-K language (risk factors, executives, litigation) predict future earnings and returns, and investors under-react. | Cohen, Malloy & Nguyen, "Lazy Prices", J. Finance 75(3), 2020 | Filing evidence pack (#35) |
| 3–12 month winners tend to keep outperforming; momentum strategies crash after sharp market falls, when past losers rebound sharply in panic states. | Jegadeesh & Titman, J. Finance 1993; Daniel & Moskowitz, "Momentum Crashes", J. Financial Economics 2016 | Relative strength and staged entries (#36, D12), #55 |
| Investors sell winners too early and hold losers too long (the disposition effect). | Odean, "Are Investors Reluctant to Realize Their Losses?", J. Finance 1998 | Written sell-review rules and a decision journal (#32) |
| Sell only if the thesis was wrong, the company deteriorated, or a clearly better opportunity exists; not on market fears. | Fisher, *Common Stocks and Uncommon Profits*, 1958 | #32 sell-review categories, D12 |
| Lynch's six stock categories include cyclicals, where a low P/E can mark a peak. | Lynch, *One Up on Wall Street* | CYCLICAL flag (#15), Lynch lens (#27) |
| A P/E at half the growth rate (PEG 0.5) is very positive; at twice the growth rate (PEG 2) very negative. Lynch's growth is a multi-year rate. | Lynch, *One Up on Wall Street* | PEG ceiling 2 kept (#20, D21) |
| Own audit, Nov 2026: median PEG 0.52 across SPY (mixed GAAP/adjusted basis); Energy names at "0 of 4 yrs" (SBC row absent); a memory maker passing trend consistency on one boom year; a lender passing on cash-flow metrics. | Repo exports, results/*_2026-11-19.md | #5/#6, #4, #15, #9 |
| Own audit, Nov 2026: against SEC true-TTM revenue growth (49 names), the latest-quarter YoY and latest-FY growth each miss by a median of 4–5 points; their mean misses by 2.3. FY error grows with months since the FY end. | SEC companyfacts vs the 2026-11-22 Yahoo snapshot, `docs/investigations/2026-11-growth-definition.md` | One growth figure for the Rule of 40 and P/S (#67, D22) |
| Opportunistic insider trades predict returns; routine ones don't | Cohen, Malloy & Pomorski, J. Finance 67(3), 2012 | #51 |
| CEO ownership > 10% is followed by 4–10% annual abnormal returns, strongest with weak governance | von Lilienfeld-Toal & Ruenzi, J. Finance 69(3), 2014 | #52 |
| About 40% of US stocks suffered permanent 70%+ declines | J.P. Morgan, "The Agony & the Ecstasy" (2014, 2024) | #55, D12 |
| 3–5 year losers tend to outperform winners; no reversal for 1-year formation | De Bondt & Thaler, J. Finance 1985 | #55 |
| A fundamentals score separates winning from losing growth stocks, best as a negative signal | Mohanram, Review of Accounting Studies 2005 | #55 |
| Anomaly returns are 26% lower out of sample and 58% lower after publication | McLean & Pontiff, J. Finance 2016 | #55, methodology caution |
| Low sentiment is followed by relatively high returns on unprofitable and extreme-growth stocks; high sentiment by low returns | Baker & Wurgler, J. Finance 2006 | D16, Track B context |
| The CNN Fear & Greed index's predictive link to index returns weakened sharply after 2020 | Farrell & O'Connor, Finance Research Letters 2025 | D16 |
| The 21-day / 200-day moving-average distance predicts short-horizon returns | Avramov, Kaplanski & Subrahmanyam (SSRN 3111334) | #36, D16 |
| Consensus long-term growth forecasts for high-growth stocks are too optimistic and get revised down; those stocks then underperform | La Porta, J. Finance 1996; Bordalo, Gennaioli, La Porta & Shleifer, "Diagnostic Expectations and Stock Returns", J. Finance 2019 | Valuation-pass price label (#62, D20); extrapolated to one-year FY1 consensus as a suspected PEG bias (#20, D21) |
| Analysts revise earnings forecasts sluggishly, especially after bad news | Chan, Jegadeesh & Lakonishok, "Momentum Strategies", J. Finance 1996 | Valuation-pass price label (#62, D20); extrapolated to revenue consensus, not adopted for P/S (#20, D21) |
| Sell-side price targets are met at the 12-month horizon only about 38% of the time | Bradshaw, Brown & Huang, Review of Accounting Studies 2013 | Not a price target (D10, D20) |
| Within an industry, firms in the top quintile of SBC / sales have the highest forward P/E (28.03 vs 19.07 in the bottom quintile) and the lowest returns over the next year, about 5 percent below the bottom quintile. The post gives no SBC cutoff. | Mohanram, White & Zhao, "Stock-based Compensation, Financial Analysts, and Equity Overvaluation", CLS Blue Sky Blog, 2019 (authors' summary of their paper), https://clsbluesky.law.columbia.edu/2019/09/05/stock-based-compensation-financial-analysts-and-equity-overvaluation/ | Whether the 15% SBC cap stays a gate (#99, open) |
