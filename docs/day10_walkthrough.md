# Day 10 — Testing what the IV surface actually tells us

## What we set out to do

Days 7–9 produced IV estimates and a surface. Day 10 asks three different questions:

1. Does the numerical solver behave correctly?
2. Do the saved IVs reproduce the prices that generated them?
3. Can interpolation estimate observations that were deliberately withheld?

These questions are different from whether the data is current, or whether the model
fully represents SPY options. A successful numerical test does not answer those questions.

All Day 10 checks ran offline on the existing 1,452-row dataset. We did not download
new quotes, alter the saved market CSV, refit its IVs, or overwrite the existing figures.

## Stage 1 — Make solver failures explicit

Commit: `a0d486c` — `Validate IV inputs and verify bisection brackets`.

Files: `src/implied_volatility.py`, `src/data.py`, `tests/test_iv_solver.py`, `.gitignore`.

### One bisection implementation, two public functions

The call and put functions used to contain nearly identical loops. They now call a shared
private helper, `_solve_iv()`. The leading underscore says this is an internal helper.
Existing imports and function arguments still work:

```python
def implied_volatility_call(S, K, T, r, market_price, tolerance=1e-6, max_iterations=100):
    return _solve_iv(S, K, T, r, market_price, tolerance, max_iterations, "call")
```

The helper chooses the pricing function and price bounds based on the option type.
We store the function in `price_function` and call it later. A Python variable can refer
to a function as well as to a number or table.

### Validate inputs before calculating

```python
all(math.isfinite(v) for v in (S, K, T, r, market_price, tolerance))
```

- `math.isfinite()` rejects `NaN`, positive infinity and negative infinity.
- The generator checks each input; `all()` requires every check to pass.
- Separate checks require positive spot, strike, time and tolerance.
- Rates may be negative, so we do not require a positive rate.
- The iteration limit must be a positive integer. Booleans are rejected explicitly
  because Python otherwise treats `True` as an integer.
- Extremely large discount factors produce a clear error rather than an overflow traceback.

### Price bounds and the zero-volatility limit

The helper calculates the discounted strike, `K * exp(-r*T)`, then the relevant call
or put bounds. A price at the theoretical upper bound has no finite implied volatility
in this model and is rejected. A price exactly at the lower bound returns `0.0`.
That avoids passing zero volatility into a pricing formula that divides by volatility.
The downloader's separate 1%–300% retention filter still excludes zero-IV rows.

### Verify that bisection can reach the price

```python
low, high = 0.000001, 5.0
low_price = price_function(S, K, T, r, low)
high_price = price_function(S, K, T, r, high)
if not low_price <= market_price <= high_price:
    raise ValueError(...)
```

The target price must be between the prices at our search endpoints. This is called
bracketing the solution. A theoretically admissible price can still be unreachable
inside the chosen numerical range.

Both solvers now use the same lower endpoint. Previously, the call solver started at
1%, so it could not recover a 0.5% test volatility. We retain the 500% upper limit;
we report an unbracketed price rather than pretending every possible IV is supported.

The bisection loop itself keeps the same logic: try the midpoint, compare prices,
return when the dollar pricing error is below tolerance, otherwise keep the appropriate
half of the interval. The iteration limit remains a final stopping condition.

### Do not hide programming errors as bad market data

In `calculate_row_iv()`, the option-type check now appears **before** `try`:

```python
if option_type not in ("call", "put"):
    raise ValueError(...)
```

An accidentally typed `"calls"` should fail visibly. It should not silently turn every
result into `NaN`. Valid call/put requests with rejected prices still return `NaN`.

### Tests and repository hygiene

`tests/test_iv_solver.py` checks recovery of known IVs, repricing, invalid inputs,
unbracketed prices, iteration exhaustion, zero-volatility limits and row error handling.
The checks include 0.5%, 20% and 100% volatility. They use made-up prices generated
from known model inputs, so the expected answers are known.

`.gitignore` excludes Python caches, local virtual environments and macOS metadata
from new commits. It does not remove any already tracked files.

## Stage 2 — Audit the saved dataset and interpolation

Commit: `8932d27` — `Audit saved IVs and measure held-out interpolation errors`.

### `src/surface.py`: one interpolation function for tests and charts

`interpolate_iv(coordinates, values, query)` is now used by the surface chart and validation.

- `np.asarray(..., dtype=float)` converts inputs into numerical arrays.
- Each coordinate has two values: moneyness and days to expiry.
- There must be one decimal IV per coordinate.
- Shape and finite-value checks reject malformed inputs.
- `np.unique(..., axis=0)` detects duplicate coordinate pairs.
- `np.linalg.matrix_rank(...)` checks that points span an area instead of a single line.
  The interpolator requires at least three non-collinear points.
- `griddata(..., method="linear", rescale=True)` performs the same linear interpolation
  as before. Rescaling normalizes coordinate ranges before triangulation because days
  and moneyness have very different numerical scales. This choice affects the geometry.
- Outside the training points' convex hull—their enclosing polygon—the result stays `NaN`.
  We do not fill it with a nearest-neighbour value and conceal the absence of coverage.

In `plot_surface.py`, the new lines are:

```python
query = np.column_stack((grid_x.ravel(), grid_y.ravel()))
grid_z = interpolate_iv(coordinates, z / 100, query)
grid_z = grid_z.reshape(grid_x.shape) * 100
```

`ravel()` flattens each grid; `column_stack()` pairs its X and Y values. The shared
function uses decimal IV, so `z / 100` undoes the plot's percentage conversion.
`reshape()` restores the rectangular layout and `* 100` restores percentages for display.

### `prepare_data()`: check the saved inputs

The new `src/validate_surface.py` validates required columns, finite positive inputs,
option types, uncrossed midpoint quotes, moneyness, duplicate contracts, and consistent
spot/maturity/rate inputs. It expects one snapshot rather than several runs mixed together.

For example, `np.allclose()` allows tiny floating-point differences when checking
that `market_price == (bid + ask) / 2` and `moneyness == strike / underlying_price`.

The saved CSV predates our metadata addition. We therefore ran:

```bash
python3 -m src.validate_surface --legacy-rate 0.04
```

The `--legacy-rate` argument explicitly records the original 4% assumption. Without
that argument, a CSV missing its rate produces an error. When a future CSV contains
`risk_free_rate`, use the command without this argument; the program rejects an override.

The validator uses the **saved** underlying price ($757.3900146484375) and saved time
to expiry. It does not combine old prices with today's date or an illustrative spot.

Missing model/timestamp metadata is reported. Collection times, when present, can
show acquisition gaps but cannot establish exchange quote age. `lastTradeDate` is a
trade timestamp, not a timestamp for the bid and ask.

### `reprice()`: test numerical consistency

For every row, we insert its saved IV into the same Black–Scholes formula with its
saved inputs. `itertuples()` provides each row with named attributes.

```python
price_error = repriced - market_price
```

The error is dollars per underlying share, not IV percentage points or a full-contract
dollar amount. We use a reporting threshold of `1.1e-6` dollars to allow a small margin
around the solver's `1e-6` tolerance and CSV floating-point round trips.

**Result:** all 1,452 rows pass. Maximum absolute error is about `9.98e-7` dollars.
This validates internal consistency. It does not prove that the prices are synchronized
or that a no-dividend European model accurately describes the real contracts.

### `holdout_checks()`: estimate points the interpolator has not seen

Testing at the observations used to build an interpolator is too easy: interpolation
is designed to pass through those values. Instead, we split observations into:

- **Training points:** available to `griddata()`.
- **Test points:** withheld, then compared with the estimates.

Calls and puts are evaluated separately, within the plotting window of 0.90–1.10.

Test A hides every fifth interior strike within each expiry, starting at the third
sorted observation. Endpoints stay in training. `group.index[2:-1:5]` expresses that
selection. `points.drop(index=hidden)` forms the training table; `points.loc[hidden]`
forms the test table. The deterministic split makes reruns comparable.

Test B hides **all** observations for one expiry, fits to the remaining expiries,
and estimates the withheld expiry. Each expiry is tested in a separate fold, meaning
one separate training/test split. This tests interpolation along the time dimension.

`predict_holdout()` records the result for each test row:

- `predicted`: an estimate is available.
- `outside_training_hull`: the remaining observations do not surround the point.
- `insufficient_training_geometry`: the remaining points cannot define a surface.

Boundary expiry folds have zero coverage here. Removing the shortest or longest
expiry leaves no observations on the other side of it. Estimating it would require
extrapolation, which this method intentionally does not perform.

### `summarize_holdouts()`: understand the scores

```python
error_pp = (predicted_iv - calculated_iv) * 100
```

Predicting 0.17 when the held-out IV is 0.15 gives an error of **2 percentage points**.

- **MAE:** mean absolute error; the typical magnitude of error.
- **RMSE:** square root of the mean squared error; larger misses count more heavily.
- **Maximum absolute error:** the worst evaluated miss.
- **Coverage:** predictions made divided by predictions requested.

Errors are scored only where a prediction exists. Coverage is always shown beside
them so missing predictions cannot quietly improve the reported score. No predictions
means missing error metrics, not zero error.

Results on the existing snapshot:

| Experiment | Calls: MAE | Puts: MAE | Coverage: calls / puts |
|---|---:|---:|---:|
| Hidden strikes | 0.058 pp | 0.038 pp | 100% / 100% |
| Hidden Sep 30 expiry | 1.982 pp | 1.443 pp | 80.8% / 88.4% |
| Hidden Oct 16 expiry | 0.603 pp | 0.951 pp | 97.3% / 99.1% |
| Hidden Nov 20 expiry | 0.340 pp | 0.234 pp | 100% / 100% |

The worst hidden-Sep-30 call miss is **10.137 percentage points**. Local strike
interpolation is much easier for this dataset than estimating a missing maturity.
Do not assume smooth-looking areas between expiries have small errors.

These are reconstruction tests on our model-derived IVs. They are not a backtest,
a prediction of future volatility, or independent verification of market accuracy.

### `price_shape_checks()`: flag suspicious price patterns

For each expiry and option type, we sort by strike and calculate:

```python
slopes = np.diff(group.market_price) / np.diff(group.strike)
```

`np.diff()` subtracts consecutive values. Dividing by strike spacing matters because
strikes are not necessarily equally spaced.

Calls should decrease with strike; puts should increase. The next difference,
`np.diff(slopes)`, checks whether slopes increase as expected for a convex price curve.
The `1e-8` threshold is only a numerical tolerance, not a realistic bid/ask allowance.

The report flags 11 direction violations and 291 convexity violations among retained
midpoints. These counts concern pairs/triples, not unique bad contracts. They do not
identify executable arbitrage: bid/ask spreads, quote timing and missing strikes matter.
No calendar-arbitrage certification is attempted.

### `parity_checks()`: retain the earlier diagnostic

Calls and puts are joined by expiry and strike with `validate="one_to_one"`.
Pairs within 1% of spot are compared using the saved or explicitly supplied rate.
The report includes the IV gap and `C - P - S + K*exp(-r*T)`.

The residual remains about -$0.91 to -$1.18 across expiries. This is a diagnostic for
our no-dividend European model. It does not establish an incorrect spot price or a
tradable opportunity; dividends, early exercise and timing remain unresolved.

### `run_validation()`: preserve evidence

The runner creates `reports/day10/` and saves:

- `report.md`: readable findings and limitations.
- `repricing.csv`: all rows and their repricing errors.
- `holdout_predictions.csv`: every test observation, estimate, error and support status.
- `holdout_scores.csv`: coverage and error metrics by experiment and fold.
- `price_shape_checks.csv`: counts by expiry and option type.
- `parity.csv`: matched near-money pair diagnostics.

`hashlib.sha256()` fingerprints the input file, allowing a later run to identify the
exact dataset being tested. Python and numerical-library versions are recorded too.
These reports can be regenerated; a rerun replaces reports in the chosen output folder.
Use `--output-dir reports/another_run` if you want to keep multiple reports.

`argparse` reads command-line options. `--input` can select another saved CSV.
The CLI never imports the downloader's main block or contacts Yahoo.

### Tests for the tests

`tests/test_surface_validation.py` uses a made-up flat-plane IV function whose answers
are known. It verifies unseen interior predictions, missing extrapolations, degenerate
geometry, explicit legacy-rate handling, input errors and price-shape detection.

A leakage test changes only hidden target IVs by five percentage points. Predictions
must stay unchanged. If they move, information from the test set reached the training
calculation and the evaluation would be invalid.

All 12 new unit tests pass, as do the original Black–Scholes checks. The surface script
also rendered successfully with the shared interpolation function, without replacing
your existing PNG.

## Stage 3 — Make Day 10 repeatable

The final commit adds this walkthrough and replaces the placeholder README with
project commands and links to the evidence.

From the project folder:

```bash
python3 -m unittest discover -s tests -v
python3 test_black_scholes.py
python3 -m src.validate_surface --legacy-rate 0.04
```

After downloading a new snapshot that includes its rate and metadata:

```bash
python3 -m src.validate_surface
```

Do not add `--legacy-rate` to that command. The stored rate is authoritative.

## Day 10 conclusion and next steps

Day 10's validation work is complete. The numerical checks pass, but the surface
remains an exploratory reconstruction, with visible maturity-interpolation weaknesses.

Before stronger market conclusions:

1. Collect a new snapshot carrying the metadata already implemented in `data.py`.
2. Improve quote/underlying synchronization where the provider permits it.
3. Investigate dividends, American exercise and appropriate rates rather than changing
   spot or deleting observations just to force calls and puts to agree.
4. Add maturity coverage, especially where held-out errors are large, then rerun these
   tests. More observations may help; they are not a guarantee of accuracy.
5. Consider a model-aware, arbitrage-constrained fit only after the inputs are understood.

The downloader still filters IVs to 1%–300% and does not retain rejected rows in the
combined file. Day 10 therefore cannot measure rejection bias from this CSV alone.
The basic pricing functions still require valid positive inputs when called directly;
the new validation is at the solver and dataset boundaries.
