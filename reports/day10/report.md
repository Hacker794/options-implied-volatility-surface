# Day 10 validation report

Generated UTC: 2026-09-17T09:08:03.863367+00:00
Input: SPY_combined_iv.csv
Input SHA-256: f418495d0334511b70c2e710117d5a2684799bf3dba5560e55ccd7fc930bfbd0
Python: 3.9.6; numpy: 2.0.2; pandas: 2.3.3; scipy: 1.13.1
Rows: 1452; expirations: 5

## Provenance

- Legacy rate explicitly supplied: 0.04; not stored in original CSV.
- Pricing-model metadata missing; using the project's no-dividend Black-Scholes model.
- Missing/incomplete chain_fetched_at_utc: collection timing cannot be fully checked.
- Missing/incomplete underlying_fetched_at_utc: collection timing cannot be fully checked.
- Uses saved T and S; never substitutes today's date or a guessed spot.
- Collection timestamps do not establish exchange quote synchronization.

## Numerical repricing

Maximum absolute price error: 9.982815659e-07 dollars per share.
Rows within 1.1e-6 dollars: 1452/1452.
This checks internal model/solver consistency, not whether the model describes the market.

## Hidden-observation interpolation

All interpolation uses decimal IV, moneyness and days, linear griddata with rescale=True.
Errors below are percentage points. Unsupported predictions remain missing and count against coverage.
Hidden strikes test gaps within sampled expiries; hidden expiry folds test maturity interpolation.
Boundary expiry folds require extrapolation, so zero coverage is expected.

```text
option_type     experiment                 fold  requested  predicted  coverage_pct  mae_pp  rmse_pp  max_abs_error_pp
       call  hidden_expiry           2026-09-22         53          0        0.0000     NaN      NaN               NaN
       call  hidden_expiry           2026-09-30        120         97       80.8333  1.9821   3.1906           10.1367
       call  hidden_expiry           2026-10-16        110        107       97.2727  0.6032   0.9025            3.9124
       call  hidden_expiry           2026-11-20         30         30      100.0000  0.3405   0.3681            0.5808
       call  hidden_expiry           2026-11-30        141          0        0.0000     NaN      NaN               NaN
       call hidden_strikes every_fifth_interior         90         90      100.0000  0.0581   0.1550            0.8719
        put  hidden_expiry           2026-09-22         67          0        0.0000     NaN      NaN               NaN
        put  hidden_expiry           2026-09-30        129        114       88.3721  1.4434   1.7054            3.3886
        put  hidden_expiry           2026-10-16        110        109       99.0909  0.9514   1.1650            2.8829
        put  hidden_expiry           2026-11-20         30         30      100.0000  0.2341   0.2865            0.5844
        put  hidden_expiry           2026-11-30        120          0        0.0000     NaN      NaN               NaN
        put hidden_strikes every_fifth_interior         91         91      100.0000  0.0381   0.1048            0.6905
```

## Midpoint price-shape diagnostics

```text
    expiry option_type  rows  adjacent_pairs  direction_flags  adjacent_triples  convexity_flags
2026-09-22        call    53              52                0                51                7
2026-09-22         put    76              75                0                74                8
2026-09-30        call   135             134                1               133               33
2026-09-30         put   251             250                3               249               68
2026-10-16        call   128             127                0               126               20
2026-10-16         put   184             183                1               182               43
2026-11-20        call    86              85                1                84               11
2026-11-20         put   111             110                0               109               15
2026-11-30        call   195             194                5               193               35
2026-11-30         put   233             232                0               231               51
```

Flags use retained midpoint prices across strikes, ignoring executable spreads.
They are investigation leads, not proof of tradable arbitrage. No calendar-arbitrage test is made.

## Near-money call–put comparison

```text
            iv_gap_pp  parity_residual
expiry                                
2026-09-22   2.329509        -0.973388
2026-09-30   1.983945        -1.183449
2026-10-16   1.134843        -0.983986
2026-11-20   0.718680        -0.906135
2026-11-30   0.793113        -1.078708
```

Parity residual is C-P-S+K*exp(-r*T), for the no-dividend European model only.

## Interpretation and next work

The surfaces remain exploratory. Smoothness and small held-out errors do not validate market prices.
Targets are our own model-derived IVs, not independent truth or future quotes.
Only previously retained rows are evaluated; original solver/cleaning rejection rates are unavailable here.
Remaining limitations: dividends and American exercise omitted; assumed rates; whole-day maturities;
quote timing differences; only a few expiries; no arbitrage-free surface calibration.
Keep calls and puts separate. Investigate model and synchronized data before trading interpretations.
