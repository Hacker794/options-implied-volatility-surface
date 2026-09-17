# Options Implied Volatility Surface

A learning project that downloads SPY options, calculates Black–Scholes implied
volatility, and plots separate exploratory call and put surfaces.

## Setup

Run commands from this repository's root folder:

```bash
python3 -m pip install -r requirements.txt
```

## Download and plot

```bash
python3 -m src.data
python3 -m src.plot_smile
python3 -m src.plot_smiles
python3 -m src.plot_iv_3d
python3 -m src.plot_surface
```

`src.data` contacts Yahoo and overwrites matching raw CSVs and the combined CSV.
Plotting commands read saved data and can run offline. Market-hours collection is
preferred; usable quotes are not guaranteed. IVs use a no-dividend European model,
an assumed 4% rate and whole-day maturities. SPY model and timing limitations remain.

## Offline validation — Day 10

The existing saved snapshot has no rate metadata. Its original assumption was 4%:

```bash
python3 -m src.validate_surface --legacy-rate 0.04
```

For a new CSV containing `risk_free_rate`, omit `--legacy-rate`:

```bash
python3 -m src.validate_surface
```

Use `--input PATH` for another snapshot and `--output-dir PATH` for a separate report
folder. The validator preserves the market-data file and uses saved S and T.
Outputs include repricing, held-out strike/expiry interpolation scores, coverage,
midpoint price-shape diagnostics and call–put comparisons.

```bash
python3 -m unittest discover -s tests -v
python3 test_black_scholes.py
```

## Read the results

- [Day 10 walkthrough: code explanations, stages and findings](docs/day10_walkthrough.md)
- [Generated validation report](reports/day10/report.md)
- [Interpolation scores](reports/day10/holdout_scores.csv)

Numerical repricing passes on the saved dataset; reconstruction across missing
expiries is less reliable than within an expiry. This project does not certify an
arbitrage-free surface or validate trading decisions.
