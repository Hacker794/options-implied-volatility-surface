import unittest

import numpy as np
import pandas as pd

from src.black_scholes import black_scholes_call
from src.surface import interpolate_iv
from src.validate_surface import prepare_data, reprice, holdout_checks, summarize_holdouts, price_shape_checks


def synthetic_snapshot():
    rows = []
    for expiry, T in [("2026-10-01", .1), ("2026-11-01", .2), ("2026-12-01", .3)]:
        for K in range(90, 111):
            sigma = .2 + .1 * (K / 100 - 1) + .05 * T
            price = black_scholes_call(100, K, T, .04, sigma)
            rows.append(dict(expiry=expiry, option_type="call", strike=K,
                             underlying_price=100, time_to_expiry=T, moneyness=K / 100,
                             market_price=price, calculated_iv=sigma, bid=price-.001,
                             ask=price+.001, price_source="mid", risk_free_rate=.04))
    return pd.DataFrame(rows)


class SurfaceValidationTests(unittest.TestCase):
    def test_linear_plane_and_no_extrapolation(self):
        coords = np.array([[.9, 10], [1.1, 10], [.9, 50], [1.1, 50]])
        values = .2 + coords[:, 0] * .01 + coords[:, 1] * .001
        predictions = interpolate_iv(coords, values, [[1, 30], [1, 100]])
        self.assertAlmostEqual(predictions[0], .24)
        self.assertTrue(np.isnan(predictions[1]))

    def test_geometry_rejected(self):
        with self.assertRaisesRegex(ValueError, 'non-collinear'):
            interpolate_iv([[.9, 10], [1, 10], [1.1, 10]], [.2, .2, .2], [[1, 10]])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            interpolate_iv([[.9, 10], [.9, 10], [1.1, 50]], [.2, .2, .2], [[1, 20]])

    def test_legacy_rate_must_be_explicit(self):
        data = synthetic_snapshot().drop(columns="risk_free_rate")
        with self.assertRaisesRegex(ValueError, 'legacy-rate'):
            prepare_data(data)
        prepared, notes = prepare_data(data, legacy_rate=.04)
        self.assertTrue(prepared.risk_free_rate.eq(.04).all())
        self.assertTrue(any('Legacy rate' in n for n in notes))

    def test_input_errors(self):
        original = synthetic_snapshot()
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            prepare_data(pd.concat([original, original.iloc[:1]]))
        bad = original.copy()
        bad.loc[0, 'moneyness'] = .5
        with self.assertRaisesRegex(ValueError, 'moneyness'):
            prepare_data(bad)
        bad = original.copy()
        bad.loc[0, 'calculated_iv'] = np.nan
        with self.assertRaisesRegex(ValueError, 'infinite'):
            prepare_data(bad)
        with self.assertRaisesRegex(ValueError, 'omit'):
            prepare_data(original, .04)

    def test_repricing_detects_wrong_iv(self):
        data = synthetic_snapshot()
        self.assertLess(reprice(data).abs_price_error.max(), 1e-10)
        data.loc[0, 'calculated_iv'] += .05
        self.assertGreater(reprice(data).abs_price_error.max(), .01)

    def test_hidden_observations_and_coverage(self):
        data = synthetic_snapshot()
        predictions = holdout_checks(data)
        summary = summarize_holdouts(predictions)
        # A plane is exactly recoverable at unseen interior coordinates.
        self.assertLess(predictions.error_pp.abs().max(), 1e-10)
        interior = summary[summary.fold == '2026-11-01'].iloc[0]
        self.assertEqual(interior.coverage_pct, 100)
        boundary = summary[summary.fold == '2026-10-01'].iloc[0]
        self.assertEqual(boundary.coverage_pct, 0)
        self.assertTrue(np.isnan(boundary.mae_pp))
        # Shift ONLY held-out strikes: predictions must not move with targets.
        changed = data.copy()
        hidden_rows = predictions[predictions.experiment == 'hidden_strikes']
        for row in hidden_rows.itertuples():
            changed.loc[(changed.expiry == row.expiry) & (changed.strike == row.strike), 'calculated_iv'] += .05
        changed_predictions = holdout_checks(changed)
        actual = changed_predictions[changed_predictions.experiment == 'hidden_strikes']
        np.testing.assert_allclose(actual.predicted_iv, hidden_rows.predicted_iv)
        np.testing.assert_allclose(actual.error_pp, -5, atol=1e-10)

    def test_midpoint_shape_flags(self):
        data = synthetic_snapshot().iloc[:3].copy()
        data['market_price'] = [3, 5, 2]
        result = price_shape_checks(data).iloc[0]
        self.assertEqual(result.direction_flags, 1)
        self.assertEqual(result.convexity_flags, 1)
