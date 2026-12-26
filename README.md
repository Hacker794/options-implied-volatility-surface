# SPY implied volatility surface

How accurately can you estimate an option’s implied volatility when its strike or expiry is missing? This project uses Black–Scholes to recover implied volatility from SPY option prices, then builds separate surfaces for calls and puts.

![Call and put implied volatility by strike relative to spot and time to expiry](figures/SPY_iv_surfaces.png)

## What the tests show

On the [saved snapshot](reports/day10/report.md), the solver reproduced **all 1,452 input prices** to within $0.0000011 per share. That tests the numerical solver. A harder test is to hide quotes and estimate their implied volatility from neighbouring observations.

| Observations removed | Calls: mean absolute error | Puts: mean absolute error |
| --- | ---: | ---: |
| Every fifth interior strike | 0.0581 pp (90/90) | 0.0381 pp (91/91) |
| Entire 30 September 2026 expiry | 1.9821 pp (97/120) | 1.4434 pp (114/129) |

Errors are in volatility percentage points (pp). Counts show how many missing observations the model could estimate. The model filled every gap in the strike test but missed some quotes when a whole expiry was removed. It did not extrapolate to the shortest or longest expiry.

[Validation report](reports/day10/report.md) · [All scores](reports/day10/holdout_scores.csv) · [Method and code](docs/day10_walkthrough.md)

## Reproduce the saved results

From the repository root, use the existing data first. No live quotes are needed.

```bash
python3 -m pip install -r requirements.txt
python3 -m src.plot_surface
python3 -m src.validate_surface --legacy-rate 0.04 --output-dir reports/local
```

The saved CSV lacks rate metadata. The validation command supplies the original 4% assumption and writes a separate report so the committed results stay intact.

## Run the tests

```bash
python3 -m unittest discover -s tests -v
python3 test_black_scholes.py
```

## Collect new quotes

**Back up the saved data first.** The download step overwrites matching raw CSVs and the combined CSV. The plotting commands read local data. Yahoo may not return usable quotes outside market hours.

```bash
python3 -m src.data
python3 -m src.plot_smile
python3 -m src.plot_smiles
python3 -m src.plot_iv_3d
python3 -m src.plot_surface
```

For a fresh snapshot with rate metadata, run `python3 -m src.validate_surface` without the legacy rate.

## Limitations

The model assumes European exercise, no dividends and whole-day maturities. SPY options allow early exercise, and quote times may differ. The interpolation tests compare estimates against implied volatilities from the same model, not future market prices. The surface is exploratory and is not constrained to be arbitrage-free.
