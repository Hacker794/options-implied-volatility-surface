"""Offline Day 10 audit. Reads a saved snapshot; never downloads market data."""

import argparse
import hashlib
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import QhullError

from src.black_scholes import black_scholes_call, black_scholes_put
from src.surface import interpolate_iv


def prepare_data(data, legacy_rate=None):
    """Validate a single saved snapshot without replacing its historical inputs."""
    numeric = ["strike", "underlying_price", "time_to_expiry", "moneyness",
               "market_price", "calculated_iv", "bid", "ask"]
    required = numeric + ["expiry", "option_type", "price_source"]
    missing = sorted(set(required) - set(data.columns))
    if missing:
        raise ValueError(f"Missing columns: {missing}")
    if data.empty:
        raise ValueError("Input dataset is empty.")
    data = data.copy()
    notes = []
    if "risk_free_rate" not in data:
        if legacy_rate is None or not np.isfinite(legacy_rate):
            raise ValueError("Missing saved rate. Supply --legacy-rate only if the original rate is known.")
        data["risk_free_rate"] = legacy_rate
        notes.append(f"Legacy rate explicitly supplied: {legacy_rate}; not stored in original CSV.")
    elif legacy_rate is not None:
        raise ValueError("Saved rate exists; omit --legacy-rate to avoid overriding it.")
    numeric += ["risk_free_rate"]
    for column in numeric:
        data[column] = pd.to_numeric(data[column], errors="raise")
    if not np.isfinite(data[numeric].to_numpy()).all():
        raise ValueError("Input contains missing/infinite numerical values.")
    if not (data[numeric[:-1]] > 0).all().all():
        raise ValueError("Prices, strikes, time, IV and moneyness must be positive.")
    if not data["option_type"].isin(["call", "put"]).all():
        raise ValueError("Unknown option type.")
    if not data["price_source"].eq("mid").all():
        raise ValueError("This validation expects midpoint-based quotes only.")
    if (data["ask"] < data["bid"]).any():
        raise ValueError("Crossed quotes found.")
    if not np.allclose(data.market_price, (data.bid + data.ask) / 2, rtol=0, atol=1e-8):
        raise ValueError("market_price does not equal the bid/ask midpoint.")
    if not np.allclose(data.moneyness, data.strike / data.underlying_price, rtol=0, atol=1e-10):
        raise ValueError("Saved moneyness does not match strike / underlying_price.")
    if data.duplicated(["expiry", "option_type", "strike"]).any():
        raise ValueError("Duplicate contracts: do not mix multiple snapshots.")
    pd.to_datetime(data.expiry, format="%Y-%m-%d", errors="raise")
    if data.underlying_price.nunique() != 1:
        raise ValueError("Expected one underlying-price input for this snapshot.")
    if (data.groupby("expiry")[["time_to_expiry", "risk_free_rate"]].nunique() > 1).any().any():
        raise ValueError("Inconsistent maturity or rate within an expiry.")
    if data.groupby("expiry").time_to_expiry.first().duplicated().any():
        raise ValueError("Different expiries have identical saved maturities.")
    if "pricing_model" in data:
        if not data.pricing_model.eq("Black-Scholes, no dividends").all():
            raise ValueError("This audit supports only the no-dividend Black-Scholes model.")
    else:
        notes.append("Pricing-model metadata missing; using the project's no-dividend Black-Scholes model.")
    for column in ["chain_fetched_at_utc", "underlying_fetched_at_utc"]:
        if column not in data or data[column].isna().any():
            notes.append(f"Missing/incomplete {column}: collection timing cannot be fully checked.")
        else:
            pd.to_datetime(data[column], utc=True, errors="raise")
    if {"chain_fetched_at_utc", "underlying_fetched_at_utc"}.issubset(data):
        chain = pd.to_datetime(data.chain_fetched_at_utc, utc=True)
        spot = pd.to_datetime(data.underlying_fetched_at_utc, utc=True)
        lag = (chain - spot).dt.total_seconds().abs().max()
        notes.append(f"Maximum absolute collection-time gap: {lag:.3f} seconds (not exchange-quote age).")
    return data, notes


def reprice(data):
    """Insert saved IV back into the SAME model with saved S, K, T and r."""
    result = data.copy()
    result["repriced"] = [
        (black_scholes_call if row.option_type == "call" else black_scholes_put)(
            row.underlying_price, row.strike, row.time_to_expiry,
            row.risk_free_rate, row.calculated_iv
        ) for row in result.itertuples()
    ]
    result["price_error"] = result.repriced - result.market_price
    result["abs_price_error"] = result.price_error.abs()
    result["within_solver_tolerance"] = result.abs_price_error <= 1.1e-6
    return result


def price_shape_checks(data):
    """Flag midpoint monotonicity/convexity failures; not an arbitrage certificate."""
    records = []
    for (expiry, side), group in data.groupby(["expiry", "option_type"]):
        group = group.sort_values("strike")
        slopes = np.diff(group.market_price) / np.diff(group.strike)
        # Calls should decrease with strike; puts should increase.
        bad_direction = slopes > 1e-8 if side == "call" else slopes < -1e-8
        records.append(dict(expiry=expiry, option_type=side, rows=len(group),
                            adjacent_pairs=len(slopes), direction_flags=int(bad_direction.sum()),
                            adjacent_triples=max(0, len(slopes)-1),
                            convexity_flags=int((np.diff(slopes) < -1e-8).sum())))
    return pd.DataFrame(records)


def parity_checks(data):
    calls = data[data.option_type == "call"]
    puts = data[data.option_type == "put"]
    pairs = calls.merge(puts, on=["expiry", "strike"], suffixes=("_call", "_put"), validate="one_to_one")
    pairs = pairs[pairs.moneyness_call.between(0.99, 1.01)].copy()
    pairs["iv_gap_pp"] = 100 * (pairs.calculated_iv_put - pairs.calculated_iv_call)
    pairs["parity_residual"] = (
        pairs.market_price_call - pairs.market_price_put - pairs.underlying_price_call
        + pairs.strike * np.exp(-pairs.risk_free_rate_call * pairs.time_to_expiry_call)
    )
    return pairs[["expiry", "strike", "iv_gap_pp", "parity_residual"]]


def predict_holdout(train, test, side, experiment, fold):
    """Fit on training points only; record unsupported test points explicitly."""
    coords = np.column_stack((train.moneyness, train.time_to_expiry * 365))
    query = np.column_stack((test.moneyness, test.time_to_expiry * 365))
    try:
        predicted = interpolate_iv(coords, train.calculated_iv.to_numpy(), query)
        status = np.where(np.isfinite(predicted), "predicted", "outside_training_hull")
    except (ValueError, QhullError):
        predicted = np.full(len(test), np.nan)
        status = np.full(len(test), "insufficient_training_geometry")
    output = test[["expiry", "strike", "moneyness", "time_to_expiry", "calculated_iv"]].copy()
    output["option_type"] = side
    output["experiment"] = experiment
    output["fold"] = fold
    output["predicted_iv"] = predicted
    output["status"] = status
    output["error_pp"] = (predicted - output.calculated_iv) * 100
    return output


def holdout_checks(data):
    """Two tests: hidden strikes, and one entirely hidden expiry at a time."""
    data = data[data.moneyness.between(0.9, 1.1)].copy()
    outputs = []
    for side in ["call", "put"]:
        points = data[data.option_type == side].sort_values(["time_to_expiry", "strike"])
        if points.empty:
            continue
        # Deterministic interior strikes; endpoints stay in training.
        hidden = []
        for _, group in points.groupby("expiry"):
            hidden.extend(group.index[2:-1:5])
        if hidden:
            outputs.append(predict_holdout(points.drop(index=hidden), points.loc[hidden],
                                           side, "hidden_strikes", "every_fifth_interior"))
        # Boundary expiries are intentionally included: coverage must reveal
        # that a linear interpolator cannot extrapolate to them.
        for expiry in points.expiry.unique():
            mask = points.expiry.eq(expiry)
            outputs.append(predict_holdout(points[~mask], points[mask], side,
                                           "hidden_expiry", expiry))
    if not outputs:
        raise ValueError("No points available in the 0.90–1.10 evaluation window.")
    return pd.concat(outputs, ignore_index=True)


def summarize_holdouts(predictions):
    records = []
    for (side, experiment, fold), group in predictions.groupby(["option_type", "experiment", "fold"]):
        errors = group.error_pp.dropna()
        records.append(dict(option_type=side, experiment=experiment, fold=fold,
                            requested=len(group), predicted=len(errors),
                            coverage_pct=100 * len(errors) / len(group),
                            mae_pp=errors.abs().mean(),
                            rmse_pp=np.sqrt((errors ** 2).mean()),
                            max_abs_error_pp=errors.abs().max()))
    return pd.DataFrame(records)


def run_validation(input_path, output_dir, legacy_rate=None):
    source_bytes = input_path.read_bytes()
    data, notes = prepare_data(pd.read_csv(input_path), legacy_rate)
    repricing = reprice(data)
    shapes = price_shape_checks(data)
    parity = parity_checks(data)
    predictions = holdout_checks(data)
    scores = summarize_holdouts(predictions)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in [("repricing", repricing), ("price_shape_checks", shapes),
                        ("parity", parity), ("holdout_predictions", predictions),
                        ("holdout_scores", scores)]:
        frame.to_csv(output_dir / f"{name}.csv", index=False)

    max_error = repricing.abs_price_error.max()
    report = ["# Day 10 validation report", "",
              f"Generated UTC: {datetime.now(timezone.utc).isoformat()}",
              f"Input: {input_path.name}",
              f"Input SHA-256: {hashlib.sha256(source_bytes).hexdigest()}",
              f"Python: {platform.python_version()}; " + "; ".join(f"{p}: {version(p)}" for p in ["numpy", "pandas", "scipy"]),
              f"Rows: {len(data)}; expirations: {data.expiry.nunique()}", "",
              "## Provenance", ""] + [f"- {note}" for note in notes]
    report += ["- Uses saved T and S; never substitutes today's date or a guessed spot.",
               "- Collection timestamps do not establish exchange quote synchronization.", "",
               "## Numerical repricing", "",
               f"Maximum absolute price error: {max_error:.10g} dollars per share.",
               f"Rows within 1.1e-6 dollars: {int(repricing.within_solver_tolerance.sum())}/{len(data)}.",
               "This checks internal model/solver consistency, not whether the model describes the market.", "",
               "## Hidden-observation interpolation", "",
               "All interpolation uses decimal IV, moneyness and days, linear griddata with rescale=True.",
               "Errors below are percentage points. Unsupported predictions remain missing and count against coverage.",
               "Hidden strikes test gaps within sampled expiries; hidden expiry folds test maturity interpolation.",
               "Boundary expiry folds require extrapolation, so zero coverage is expected.", "", "```text",
               scores.round(4).to_string(index=False), "```", "",
               "## Midpoint price-shape diagnostics", "", "```text", shapes.to_string(index=False), "```", "",
               "Flags use retained midpoint prices across strikes, ignoring executable spreads.",
               "They are investigation leads, not proof of tradable arbitrage. No calendar-arbitrage test is made.", "",
               "## Near-money call–put comparison", "", "```text",
               parity.groupby("expiry")[["iv_gap_pp", "parity_residual"]].median().round(6).to_string(), "```", "",
               "Parity residual is C-P-S+K*exp(-r*T), for the no-dividend European model only.", "",
               "## Interpretation and next work", "",
               "The surfaces remain exploratory. Smoothness and small held-out errors do not validate market prices.",
               "Targets are our own model-derived IVs, not independent truth or future quotes.",
               "Only previously retained rows are evaluated; original solver/cleaning rejection rates are unavailable here.",
               "Remaining limitations: dividends and American exercise omitted; assumed rates; whole-day maturities;",
               "quote timing differences; only a few expiries; no arbitrage-free surface calibration.",
               "Keep calls and puts separate. Investigate model and synchronized data before trading interpretations."]
    (output_dir / "report.md").write_text("\n".join(report) + "\n")
    print(f"Validated {len(data)} rows. Maximum repricing error: {max_error:.3g}")
    print(scores.round(4).to_string(index=False))
    print(f"Report: {output_dir / 'report.md'}")
    return scores


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=root / "data/clean/SPY_combined_iv.csv")
    parser.add_argument("--output-dir", type=Path, default=root / "reports/day10")
    parser.add_argument("--legacy-rate", type=float, default=None,
                        help="Explicit original rate for older CSVs missing risk_free_rate.")
    args = parser.parse_args()
    run_validation(args.input, args.output_dir, args.legacy_rate)
