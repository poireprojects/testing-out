# META, GOOGL and AMZN against VOO: manual research record (revision 2)

This is a manual research record. It is not part of INVEST-PILOT-1 and does not replace or certify that pilot's 12-stock universe.

* **Nothing executed:** no orders, fills, ledger writes or forward clock.
* **Gates unchanged:** launch **NOT APPROVED**, paid dispatch **BLOCKED**, $12.50 ceiling untouched. No network changes in this revision.
* **Revision 2:** written 2026-11-12T22:51:03Z on HEAD `f4234b1`, as uncommitted changes to this file and `DECISION.json`.
* **Revision 1:** written 18:18:26Z, commits `31cf3e5` and `f4234b1`. It is summarized under "Revision history"; `DECISION.json` keeps it verbatim.
* **Evidence cutoff:** 2026-11-12T22:37:05Z. Valuation date: the 2026-11-12 close.
* **Author:** a Claude Code session. Session policy keeps model identifiers out of repository files; the harness-reported model is stated only in the session chat and is unverified.

## Decision

**Proposed $100 paper allocation: 100% VOO.** All three stocks are valued with one method, and none trades at or below its entry ceiling. The comparison is complete for this decision: every unresolved input is listed with a bound, and none changes a decision.

| rank | stock | Nov 12 close | base fair value | value vs price | entry ceiling | decision |
|---|---|---|---|---|---|---|
| 1 | META | $623.61 | $616.7 | −1.1% | $560.6 per current share | PASS |
| 2 | GOOGL | $298.70 | $250.7 | −16.1% | $227.9 | PASS |
| 3 | AMZN | $267.44 | $197.9 | −26.0% | $179.9 | PASS |

* **Strong businesses:** Q3 revenue grew 26% (Meta), 25% (Alphabet) and 12% (Amazon, with AWS +39%).
* **META:** priced about where my base case values it. I see no disagreement with the market and no margin of safety.
* **GOOGL and AMZN:** the prices need much faster growth or higher long-run margins than my base case. Holding everything else at base:

| | 2028 growth the price needs | my base | long-run margin the price needs | my base |
|---|---|---|---|---|
| GOOGL | 19.4% | 14% | 38.9% | 33% |
| AMZN | 23.3% | 13.5% | 22.2% | 17.2% |

## What revision 2 changed

| change | effect |
|---|---|
| Amazon's Q3 2026 release, located by the director and downloaded here | AMZN valued: UNASSESSABLE → PASS |
| Alphabet 2026 capex guidance of $195–205B (director-verified) replaces $175–185B | GOOGL value −$6.2 per share: Q4 cash −$1.05, higher 2027 capex and depreciation −$5.1 |
| Meta financing after the quarter (director-verified) | value-neutral at issue; bounded effect −$6.9 to +$2.9; decision unchanged |
| Valuation method (my correction, not new evidence) | DCF replaces revision 1's P/E on financed EPS, which did not reconcile reinvestment with growth |
| Alphabet margin wording | revision 1's 36.1% → 31.8% was sequential; year over year margins rose |
| Forecasts | AMZN's 0.50 placeholder withdrawn (`not_issued`); new dated forecasts for all three |
| Prices | Nov 12 closes replace Nov 11 |

## Evidence

**Retrieved by this session (company-hosted copies):**

| document | period ended | published | location |
|---|---|---|---|
| Meta Q4 2025, Q1–Q3 2026 results | each quarter | Jan 28, Apr 29, Jul 29, Oct 21 2026 | [s21.q4cdn.com doc_news](https://s21.q4cdn.com/399680738/files/doc_news/Meta-Reports-Third-Quarter-2026-Results-2026.pdf) |
| Alphabet Q4 2025, Q1–Q3 2026 Exhibit 99.1 | each quarter | Feb 4, Apr 29, Jul 22, Oct 28 2026 | [s206.q4cdn.com](https://s206.q4cdn.com/479360582/files/doc_financials/2026/q3/2026q3-alphabet-earnings-release.pdf) |
| Amazon Q3 2026 (EX-99.1, 14 pages) | 2026-09-30 | 2026-10-29 | [s2.q4cdn.com doc_earnings](https://s2.q4cdn.com/299287126/files/doc_earnings/2026/q3/earnings-result/AMZN-Q3-2026-Earnings-Release.pdf), retrieved 22:26:43Z, SHA-256 `4a038b39…` |

The director's identifying figures for the Amazon PDF match it: operating income $28,076M, AWS +39.3%, trailing operating cash flow $168,300M, trailing free cash flow −$42,357M.

**Supplied by the director, not opened here.** The verification date is not stated separately; all were received in the 2026-11-12 revision request.
* **[Alphabet Q3 call](https://abc.xyz/investor/events/event-details/2026/2026-Q3-Earnings-Call-2026-Ujou16CTw9/default.aspx):** 2026 capex $195–205B, rising significantly in 2027. The page shows this session a Cloudflare challenge.
* **[Meta 8-K, Nov 5](https://www.sec.gov/Archives/edgar/data/1326801/000119312526450074/d166273d8k.htm):** $15B of notes, plus forward sale agreements on 46M Class A shares, including the exercised 6M-share option.
* **[Meta 424B5](https://www.sec.gov/Archives/edgar/data/1326801/000119312526446110/d44678d424b5.htm):** the additional 37.5M depositary shares of the 6.50% mandatory convertible preferred were issued Nov 2.
* **SEC access:** SEC returns 403 "Undeclared Automated Tool", and no contact may be declared.

**Prices.** Yahoo Finance chart API, Nov 12 regular-session closes (timestamp 21:00:01Z), retrieved 22:34–22:37Z: META $623.61, GOOGL $298.70, AMZN $267.44, VOO $696.00.

**Rate.** 10-year Treasury par yield 4.98% (Nov 10).

## Method (identical for all three)

**Valuation date and timing:**
* **Valuation date:** the 2026-11-12 close.
* **Opening position:** the Sep 30 cash and securities, minus debt, plus estimated Q4 2026 free cash flow from company guidance. It is treated as of the valuation date.
* **Explicit period:** FY2027–FY2036, discounted at mid-year (FY2027 at t = 0.632).

**Cash flow and reinvestment:**
* **Cash flow:** FCFF_t = NOPAT_t − net investment_t, where NOPAT_t = revenue × operating margin × (1 − tax).
* **Reinvestment:**
  * **FY2027:** net investment = capex − depreciation.
  * **From 2028:** net investment = next year's revenue increase ÷ sales-to-capital. The ratio starts at the 2027-implied level and moves linearly to its long-run value by 2031.
  * **Why the 2028 ratio starts there:** a fixed 2028 ratio would have cut Meta's 2028 capex 27% right after a 2027 increase, which no evidence supports.
* **No double use of earnings:** earnings are never both distributed and reinvested. Only NOPAT minus reinvestment is available each year. Negative FCFF must be financed, and financing at fair value is value-neutral.

**Paths:**
* **Revenue growth:** explicit for 2027 and 2028, then a linear fade to 4% in 2036.
* **Operating margin:** explicit for 2027, moving linearly to the long-run margin by 2031.

**Terminal value and discount rate:**
* **Terminal value** at 2036-12-31 = NOPAT₂₀₃₇ × (1 − g/RONIC) ÷ (WACC − g), with g = 4% and RONIC = 20%. That means 20% terminal reinvestment, or 14.55× NOPAT₂₀₃₇.
* **WACC** 9.5%: the 4.98% Treasury yield plus an assumed 4.5% equity premium, beta ≈ 1.

**From enterprise value to a per-share figure:**
* **Value per unit** = (EV + opening net cash + after-tax investments − other claims) ÷ units.
* **Units** are current-share equivalents. Stock compensation stays an operating expense, so employee issuance is not added.
* **Derived P/E** = value ÷ FY2027 NOPAT per unit. It is an output of the DCF, not an input.

**Three separate twelve-month quantities:**
* **Present fair value:** V0.
* **Fair value in 12 months:** V1 = V0(1 + WACC) − dividends.
* **Expected price in 12 months:** E[P1] = (1 + WACC)(V0 + 0.75(P0 − V0)) − dividends; 25% of the gap closes.
* **Expected excess return against VOO** = 0.25 × 1.095 × (V0/P0 − 1). The entry ceiling is V0/1.10, where the expected excess is +2.74 points.

## META: PASS, ceiling $560.6 per current share

**Sourced (Q3 2026 unless noted):**
* **Revenue** $64.60B (+26%).
* **Operating income** $12.99B after a $9.89B settlement charge (payments of up to about $18.59B).
* **Cash and capital:** capex $34.91B; cash and securities $82.45B; long-term debt $80.92B; non-marketable investments $32.62B.
* **Guidance:** Q4 revenue $73–76B; 2026 expenses $175–179B and capex $135–145B.
* **Class C:** one Class C share per Class A/B share; charter effective 2027-01-19. One current share is therefore one A plus one C.

**Margins fell year over year (2026 normalized):**

| quarter | 2025 | 2026 | change |
|---|---|---|---|
| Q1 | 41.5% | 40.6% | −0.9 pt |
| Q2 | 43.0% | 32.8% | −10.2 pt |
| Q3 | 40.1% | 35.4% | −4.7 pt |
| Q4 | 41.3% | 33.0% (guidance-implied) | −8.3 pt |

**Opening position:** net debt −$24.0B (Q4 capex of $54.2B against Q4 earnings), investments +$32.6B, settlement −$9.89B. That is −$0.49 per unit.

| FY2027 inputs → outputs | bear | base | bull |
|---|---|---|---|
| 2027 growth / margin / tax | 10% / 28% / 18% | 18% / 32.5% / 16% | 24% / 36% / 15% |
| 2027 capex / depreciation ($B) | 185 / 43 | 180 / 44 | 190 / 45 |
| 2028 growth; long-run margin; long-run sales-to-capital | 7%; 30%; 0.6 | 14%; 36%; 0.9 | 20%; 40%; 1.1 |
| NOPAT 2027 / FCFF 2027 / FCFF 2028 ($B) | 64.7 / −77.3 / −73.3 | 82.5 / −53.5 / −44.6 | 97.2 / −47.8 / −36.7 |
| implied 2028 capex ($B); terminal share of EV | 197; 86% | 193; 75% | 210; 73% |
| value per current share (derived P/E) | $299 (11.9×) | $617 (19.2×) | $949 (25.1×) |

**Financing after the quarter.** Terms come from the director's documents; nothing here was downloaded.

| status | instrument | known | unresolved |
|---|---|---|---|
| issued | $15B notes | amount | coupons, maturities |
| issued | 6.50% mandatory convertible preferred | additional 37.5M depositary shares issued Nov 2 | base size, liquidation preference, proceeds, conversion rates and date |
| settling later | forward sales | 46M Class A shares (6M option included) | forward price, settlement dates, Class C adjustment |
| proposed | Class C share program | about $60B | mechanism, timing, price |

**Treatment:**
* Notes and preferred add cash plus an equal debt or claim at issue, so they net to zero.
* Settling or proposed stock changes value per unit by (issue price − fair value) × new units ÷ total units.

**Bounds:**

| item | range | effect per unit |
|---|---|---|
| forward price | $580–650 | −$0.64 to +$0.58 |
| $60B Class C sold | at $500–700 | −$5.20 to +$2.69 |
| preferred dividend carry | $10–30B over 3 years | −$0.31 to −$0.92 |
| notes negative carry | 1 year | up to −$0.09 |

**Net effect:** combined −$6.85 to +$2.92, so value runs $609.9–619.6 and the ceiling $554–563. The PASS holds under every combination.

**GAAP versus economic EPS.** FY2027 GAAP EPS will use post-dividend weighted shares (about half these figures), exclude unsettled forward shares and deduct preferred dividends.

**Expectations.** The price implies 14.3% growth in 2028 (base 14%) or a 36.3% long-run margin (base 36%): no disagreement.

**Strongest counterargument.** Ad prices rose 14% while headcount fell 15%. A 39% long-run margin gives $677.

## GOOGL: PASS, ceiling $227.9

**Sourced (Q3 2026):**
* Revenue $127.58B (+25%); Search & other +12%; Cloud $30.71B (+103%) at a 36.2% margin.
* Capex $51.36B; cash and securities $265.1B; long-term debt $125.1B; non-marketable securities $135.2B.
* **Completed 2026 financing:**
  * A $49.6B June raise: $30.5B common and $19.06B of 6.25% preferred.
  * ATM sales of $12.4B, with $27.6B of capacity remaining; that remainder is a plan.
  * $85.2B of debt.

**Margins.** Year over year, the operating margin rose in each 2026 quarter, by a shrinking amount:

| quarter | 2025 | 2026 | change |
|---|---|---|---|
| Q1 | 33.9% | 36.1% | +2.2 pt |
| Q2 | 32.4% | 34.0% | +1.6 pt |
| Q3 | 30.5% | 31.8% | +1.3 pt |

* **Sequential:** within 2026 it fell 4.3 points from Q1 to Q3. 2025 fell 3.4 points over the same quarters.
* **Depreciation** grew 44%, 42% and 49% year over year.
* **The risk is forward-looking:** the capex step-up is now guided, but compression has not shown up in year-over-year results yet.

**Other income reconciled.** Nine-month 2026 other income of $127,478M breaks down as:
* equity securities: +$127,282M (tax effect $28.2B);
* interest income and expense: +$4,579M and −$2,778M;
* debt securities: −$526M;
* equity-method results: −$118M;
* FX and other: −$961M.

All of it sits outside NOPAT:
* **Interest** is reflected through net cash.
* **Securities gains and losses** are reflected through the investment value: $107.0B after tax, or $8.65 per share; bear ×0.7, bull untaxed.
* **The low-P/E trap:** GAAP trailing EPS of $19.15 implies a 15.6× P/E; recurring earnings imply about 27×.

**Capex update.**
* **Q4 2026:** $63–73B implied (midpoint $68.0B).
* **2027 base:** $260B (+30%) with $51.5B of depreciation. That cuts the 2027 margin to 30.5%, from 31% before.
* **Effect:** −$6.2 per share.

**Opening position:** net cash $117.0B, investments $107.0B, the preferred as a −$19.06B claim. That is +$16.57 per share.

| FY2027 inputs → outputs | bear | base | bull |
|---|---|---|---|
| 2027 growth / margin / tax | 12% / 27.5% / 19% | 19% / 30.5% / 17% | 26% / 33.5% / 15% |
| 2027 capex / depreciation ($B) | 280 / 53 | 260 / 51.5 | 260 / 51.5 |
| 2028 growth; long-run margin; long-run sales-to-capital | 8%; 28%; 0.7 | 14%; 33%; 1.0 | 18%; 37%; 1.3 |
| NOPAT 2027 / FCFF 2027 / FCFF 2028 ($B) | 124.1 / −102.9 / −95.2 | 149.8 / −58.7 / −42.2 | 178.4 / −30.1 / −6.1 |
| implied 2028 capex ($B); terminal share of EV | 293; 81% | 278; 73% | 284; 70% |
| value per share (derived P/E) | $142 (14.2×) | $251 (20.7×) | $367 (25.5×) |

**Expectations.** The price needs 19.4% growth in 2028 or a 38.9% long-run margin, against my 14% and 33%. No long-run capital efficiency reaches the price on its own. Q4 2026 and Q1 2027 margins, Search growth and the 2027 capex amount will test this.

**Strongest counterargument.** Cloud doubled with a backlog above $460B (Q1). At 8.5% WACC the value is $313, above the price.

## AMZN: PASS, ceiling $179.9

**Sourced (Q3 2026):**
* **Sales** $201.9B (+12%; Prime Day shifted into Q2). North America +6%, International +5%, AWS $46.0B (+39.3%).
* **Operating income** $28.1B (13.9% margin), of which AWS $17.8B (38.7% margin).
* **Trailing twelve months:** operating income $104.4B; operating cash flow $168.3B; net capex $210.7B; free cash flow −$42.4B.
* **Balance sheet:** long-term debt $173.1B, up $107.5B this year; cash and securities $114.2B.
* **Guidance:** Q4 sales $240–247B and operating income $28.5–33.5B; 2026 cash capex about $220B.
* **AWS outlook:** management "projects" AWS growth above 40% in 2027 and 2028. That is a forecast, used at face value only in the bull case.

**Investment gains separated:**
* **The low-P/E trap:** trailing GAAP EPS of $12.37 implies a 21.6× P/E; recurring NOPAT per share ($7.54) implies 35.5×.
* **Unsplit line:** the release does not break down the $68.4B of nine-month other income.
* **Further gains in OCI:** unrealized gains on available-for-sale securities add $105.1B pre-tax there.
* **Investment value** is a derived bound, because the 10-Q carrying value is missing:
  * **Base, $192.5B after tax ($17.62 per share):** 2026 marks plus $63.3B of cash invested, minus about $39.7B of tax. The base excludes the unknown 2025 carrying value.
  * **Range:** $14.07 per share, up to $29.20 (all other assets).

**Opening position:** net debt −$65.2B. Q4 free cash flow is estimated from guidance; the current portion of debt and finance-lease liabilities are excluded as unknown.

**Depreciation.** The release reports depreciation only together with lease and content amortization. 2027 therefore uses a $90B "depreciation-equivalent", derived from the trailing cash identity ($66.0B) scaled by the growth in net P&E.

**Long-run margins** are mix-derived for 2031: base 35.5% AWS at 33% plus retail at 8.5% gives 17.2%; bear 13.1%; bull 20.6%.

| FY2027 inputs → outputs | bear | base | bull |
|---|---|---|---|
| AWS / retail growth; AWS / retail margin | 25% / 6%; 30% / 6.0% | 35% / 9%; 34% / 7.5% | 40% / 11%; 37% / 8.5% |
| total 2027 growth / margin / tax | 10.0% / 11.8% / 23% | 14.5% / 14.1% / 21% | 17.1% / 15.7% / 19% |
| 2027 capex / depreciation-equivalent ($B) | 270 / 85 | 250 / 90 | 260 / 95 |
| 2028 growth; long-run margin; long-run sales-to-capital | 8.6%; 13.1%; 0.8 | 13.5%; 17.2%; 1.1 | 17.6%; 20.6%; 1.4 |
| NOPAT 2027 / FCFF 2027 / FCFF 2028 ($B) | 82.5 / −102.5 / −95.4 | 105.6 / −54.4 / −39.2 | 123.3 / −41.7 / −19.0 |
| value per share (derived P/E) | $92 (12.1×) | $198 (20.5×) | $320 (28.3×) |

**Missing fields.** None changes the decision:
* carrying value of investments ($14–29 per share);
* the composition of other income;
* the depreciation split (about ±$2);
* finance leases and current debt (under $4);
* commitments, 2027 capex guidance, and financing after Sep 30.

**Expectations.** The price needs 23.3% growth in 2028 or a 22.2% long-run margin.

**Strongest counterargument.** AWS is re-accelerating with record margins, and the bull case ($320) is above the price.

## Sensitivity (base value per share; one input at a time)

| input (low / high) | META | GOOGL | AMZN |
|---|---|---|---|
| WACC 8.5% / 10.5% | 787 / 500 | 313 / 208 | 252 / 161 |
| terminal growth 3% / 5% | 553 / 708 | 227 / 285 | 179 / 226 |
| terminal RONIC 12% / 30% | 539 / 655 | 222 / 265 | 173 / 210 |
| long-run sales-to-capital −0.3 / +0.3 | 579 / 637 | 239 / 257 | 184 / 206 |
| long-run margin −3 / +3 pt | 556 / 677 | 226 / 275 | 157 / 239 |
| 2028 growth −4 / +4 pt | 535 / 710 | 220 / 285 | 175 / 224 |
| 2027 capex −$20B / +$20B | 633 / 601 | 254 / 247 | 202 / 194 |

Read across the rows:
* **META:** the price sits inside most ranges.
* **GOOGL:** the price is exceeded only at 8.5% WACC.
* **AMZN:** no single change reaches the price; only the joint bull case does.

## Present value, 12-month value and expected return

| | META | GOOGL | AMZN |
|---|---|---|---|
| present fair value V0 | $616.7 | $250.7 | $197.9 |
| fair value in 12 months V1 | $673.2 | $273.6 | $216.7 |
| expected price in 12 months E[P1] | $678.8 | $313.0 | $273.8 |
| expected 12-month total return | 9.2% | 5.1% | 2.4% |
| expected excess vs VOO (bear / bull) | −0.3 pp (−14.2 / +14.3) | −4.4 pp (−14.3 / +6.3) | −7.1 pp (−18.0 / +5.4) |

## Allocation and dollars at $100

**Allocation:** 100% VOO. This is final for this comparison because all three were assessed. Revision 1 called the same allocation final while Amazon was unassessable; it should have been provisional.

**What a winning pick is worth at this size:**
* A 10% position is $10. Beating VOO by 10 points adds $1.00 gross.
* A modeled round trip costs $0.06–0.08.
* The registered monthly model call is estimated at $0.14–0.32, so 4–7 months of calls erase that $1.
* This session's cost is unknown, and not zero.

The forecasts are gross. They are not claims about net return.

## Forecasts (revision 2, issued 2026-11-12T22:51:03Z; subjective, uncalibrated)

**Definitions:**
* **Probability** = P(stock total return > VOO total return) over the window.
* **Excess return** = stock total return − VOO total return, in percentage points.
* **Total return** counts dividends (not reinvested) and every distributed security, including META Class C, valued at the end close.

**Window:**
* **Start:** the close of the first full NYSE session after this revision's final response (expected 2026-11-13).
* **End:** the last session on or before the anniversary (expected 2027-11-12).
* **Prices:** null until observed.

**Assumptions:**
* VOO is fairly priced and earns 9.5%.
* Each stock earns 9.5% at fair value.
* 25% of the price-value gap closes in 12 months.
* Tracking error is 27 points (normal approximation).

| stock | expected excess | P(beats VOO) | direction |
|---|---|---|---|
| META | −0.3 pp | 0.496 | underperform (a coin flip, still scored) |
| GOOGL | −4.4 pp | 0.435 | underperform |
| AMZN | −7.1 pp | 0.396 | underperform |

**Scoring:**
* A wrong direction fails the forecast. Missing data is unscorable.
* Calibration uses these revision-2 forecasts only.
* These are observations, not simulated executions.

## Invalidators (revise the business view in a new revision; keep this record)

* **META:**
  * A 2027 expense outlook with a midpoint ≤ $191B.
  * Or Q4 2026 revenue ≥ $76B at an operating margin ≥ 36%.
* **GOOGL:**
  * Q4 2026 or Q1 2027 operating margin ≥ 33.5% with Search & other ≥ 15%.
  * Or Cloud growth ≥ 80% with Cloud margin ≥ 40% in both quarters.
* **AMZN:**
  * Operating margin ≥ 16% in two consecutive quarters by Q2 2027.
  * Or AWS growth ≥ 40% with AWS margin ≥ 38% in Q4 2026 and Q1 2027.
* **Reconsider buying** at or below the ceilings, absent an opposite invalidator.

## The director's record

Unchanged and separate: PASS at $628.77, $27.85 EPS, $613 at 22×, reconsider near $500, 55% confidence.

My $616.7 comes from the DCF; its derived P/E is 19.2× on $32.08 of FY2027 economic EPS. It is close to $613 by coincidence, not construction. My ceiling is $560.6, and my P(META beats VOO) is 0.496.

## Revision history

**Revision 1** (2026-11-12T18:18:26Z; commits `31cf3e5` and `f4234b1`; Nov 11 prices; superseded before its observation window began):

| | value | ceiling | decision | forecast |
|---|---|---|---|---|
| META | $581 | $528 | PASS | −1.9 pp, P 0.47 |
| GOOGL | $246 | $223 | PASS | −4.1 pp, P 0.44 |
| AMZN | – | – | UNASSESSABLE | 0.50 placeholder |

* **Method:** a P/E on fully financed EPS.
* **Allocation:** 100% VOO.
* **META and GOOGL forecasts:** kept unchanged and scored separately as revision-1 records.
* **AMZN placeholder:** reclassified as `forecast_status: not_issued`, probability null, and excluded from all scoring.

**Errors corrected in this revision:**
* the method;
* the claim that the earnings yield of new stock equals the after-tax cost of debt;
* the sequential margin claim;
* the unreconciled other income;
* the premature "final" allocation;
* the forecast placeholder.

## Limits

* **Sources:** earnings releases, not 10-Qs.
* **Value drivers:** WACC, the long-run margin and growth dominate, and the terminal value is 73–81% of EV.
* **Simplifications:** book tax rates (the cash-tax deferral is not credited), and Q4 2026 treated at the valuation date.
* **Missing yardsticks:** no consensus; VOO's own return is assumed.
* **Scope:** no edge is established.
