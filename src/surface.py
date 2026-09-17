"""Shared linear interpolation for plotting and independent validation."""

import numpy as np
from scipy.interpolate import griddata


def interpolate_iv(coordinates, values, query):
    """Coordinates are (moneyness, days); values and results are decimal IV."""
    coordinates = np.asarray(coordinates, dtype=float)
    values = np.asarray(values, dtype=float)
    query = np.asarray(query, dtype=float)
    if coordinates.ndim != 2 or coordinates.shape[1] != 2:
        raise ValueError("Expected two coordinate columns: moneyness and days.")
    if values.shape != (len(coordinates),):
        raise ValueError("Expected one IV per coordinate pair.")
    if query.ndim != 2 or query.shape[1] != 2:
        raise ValueError("Query points must have two coordinate columns.")
    if not all(np.isfinite(a).all() for a in (coordinates, values, query)):
        raise ValueError("Interpolation inputs must be finite.")
    if len(np.unique(coordinates, axis=0)) != len(coordinates):
        raise ValueError("Duplicate coordinate pairs must be resolved first.")
    if len(coordinates) < 3 or np.linalg.matrix_rank(
        coordinates - coordinates.mean(axis=0)
    ) < 2:
        raise ValueError("Interpolation needs at least three non-collinear points.")
    # Linear griddata returns NaN outside the training points' convex hull.
    return griddata(coordinates, values, query, method="linear", rescale=True)
