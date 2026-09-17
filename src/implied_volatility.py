"""Bisection IV solvers for the European, no-dividend model."""

import math

from src.black_scholes import black_scholes_call, black_scholes_put


def _solve_iv(S, K, T, r, market_price, tolerance, max_iterations, option_type):
    # Reject invalid inputs before logarithms, square roots or comparisons.
    if not all(math.isfinite(v) for v in (S, K, T, r, market_price, tolerance)):
        raise ValueError("All numerical inputs must be finite.")
    if S <= 0 or K <= 0 or T <= 0 or tolerance <= 0:
        raise ValueError("S, K, T and tolerance must be positive.")
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int) or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer.")

    try:
        discounted_strike = K * math.exp(-r * T)
    except OverflowError as exc:
        raise ValueError("Discounted strike overflowed; check r and T.") from exc
    if not math.isfinite(discounted_strike) or discounted_strike <= 0:
        raise ValueError("Discounted strike must be finite and positive.")

    if option_type == "call":
        lower_bound, upper_bound = max(S - discounted_strike, 0.0), S
        price_function = black_scholes_call
    else:
        lower_bound, upper_bound = max(discounted_strike - S, 0.0), discounted_strike
        price_function = black_scholes_put

    if market_price < lower_bound or market_price >= upper_bound:
        raise ValueError("Price is outside the bounds for a finite model IV.")
    if market_price == lower_bound:
        # Zero volatility is a limiting case; do not divide by zero in BS.
        return 0.0

    low, high = 0.000001, 5.0
    low_price = price_function(S, K, T, r, low)
    high_price = price_function(S, K, T, r, high)
    if not low_price <= market_price <= high_price:
        raise ValueError("Price is not bracketed by the volatility range [0.000001, 5.0].")

    for _ in range(max_iterations):
        sigma = (low + high) / 2
        model_price = price_function(S, K, T, r, sigma)
        if abs(model_price - market_price) < tolerance:
            return sigma
        if model_price > market_price:
            high = sigma
        else:
            low = sigma

    raise ValueError("Implied volatility solver did not converge.")


def implied_volatility_call(S, K, T, r, market_price, tolerance=1e-6, max_iterations=100):
    return _solve_iv(S, K, T, r, market_price, tolerance, max_iterations, "call")


def implied_volatility_put(S, K, T, r, market_price, tolerance=1e-6, max_iterations=100):
    return _solve_iv(S, K, T, r, market_price, tolerance, max_iterations, "put")


if __name__ == "__main__":
    print(f"Implied Volatility Call: {implied_volatility_call(100, 100, 1, 0.05, 10.4506):.4f}")
    print(f"Implied Volatility Put: {implied_volatility_put(100, 100, 1, 0.05, 5.5735):.4f}")
