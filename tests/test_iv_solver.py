import math
import unittest

from src.black_scholes import black_scholes_call, black_scholes_put
from src.implied_volatility import implied_volatility_call, implied_volatility_put
from src.data import calculate_row_iv


class IVSolverTests(unittest.TestCase):
    def test_recover_known_volatility_and_reprice(self):
        for price, solve in [(black_scholes_call, implied_volatility_call),
                             (black_scholes_put, implied_volatility_put)]:
            for sigma in [0.005, 0.2, 1.0]:
                with self.subTest(solver=solve.__name__, sigma=sigma):
                    market = price(100, 100, 1, 0, sigma)
                    result = solve(100, 100, 1, 0, market)
                    self.assertAlmostEqual(result, sigma, places=6)
                    self.assertLess(abs(price(100, 100, 1, 0, result) - market), 1e-6)

    def test_invalid_inputs(self):
        base = dict(S=100, K=100, T=1, r=0, market_price=5)
        for solve in (implied_volatility_call, implied_volatility_put):
            for override in [dict(S=0), dict(K=-1), dict(T=0), dict(r=float('nan')),
                             dict(market_price=float('inf')), dict(market_price=-1),
                             dict(market_price=100), dict(tolerance=0),
                             dict(max_iterations=0), dict(max_iterations=1.5)]:
                with self.subTest(override=override), self.assertRaises(ValueError):
                    solve(**{**base, **override})

    def test_unbracketed_price_and_iteration_limit(self):
        price = black_scholes_call(100, 100, 1, 0, 6)
        with self.assertRaisesRegex(ValueError, 'bracketed'):
            implied_volatility_call(100, 100, 1, 0, price)
        with self.assertRaisesRegex(ValueError, 'converge'):
            implied_volatility_put(100, 100, 1, 0, 5, max_iterations=1)

    def test_zero_volatility_limit(self):
        self.assertEqual(implied_volatility_call(100, 100, 1, 0, 0), 0)

    def test_row_failure_and_bad_selector(self):
        row = {'strike': 100, 'market_price': -1}
        self.assertTrue(math.isnan(calculate_row_iv(row, 'call', 100, 1, 0)))
        with self.assertRaises(ValueError):
            calculate_row_iv(row, 'calls', 100, 1, 0)
