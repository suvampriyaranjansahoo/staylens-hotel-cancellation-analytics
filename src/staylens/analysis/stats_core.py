"""Shared statistics used by more than one analysis step, kept importable so tests can check them in isolation.

  wilson(k, n)          Wilson score interval for a proportion
  logit_fit(X, y)       logistic regression by IRLS (intercept added) -> coefficients, standard errors, log-likelihood
  n_per_arm(p1, p2)     two-sided two-proportion z-test sample size per arm (pooled variance under H0)
  mde(p1, n_arm)        smallest drop from p1 detectable with n_arm per arm (0.5 pp grid)

Nothing here reads files or prints, so importing it has no side effects.
tests/test_crosscheck.py compares every function against an independent route (scipy optimiser, closed-form power,
Monte-Carlo simulation, scikit-learn when installed). statsmodels is not a dependency of this project.
"""
import math

import numpy as np
from scipy.stats import norm


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def logit_fit(X, y, iters=50):
    X = np.column_stack([np.ones(len(X)), X]).astype(float); b = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ b)); W = p * (1 - p)
        H = X.T @ (X * W[:, None]) + 1e-8 * np.eye(len(b))
        step = np.linalg.solve(H, X.T @ (y - p)); b += step
        if np.abs(step).max() < 1e-9: break
    p = np.clip(1 / (1 + np.exp(-X @ b)), 1e-12, 1 - 1e-12)
    ll = float(np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return b, se, ll


def n_per_arm(p1, p2, alpha=.05, power=.8):
    za, zb = norm.ppf(1 - alpha / 2), norm.ppf(power); pb = (p1 + p2) / 2
    return math.ceil(((za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2) / (p1 - p2) ** 2)


def mde(p1, n_arm, alpha=.05, power=.8):
    for d in np.arange(.005, .5, .005):
        if n_per_arm(p1, p1 - d, alpha, power) <= n_arm: return d
    return float('nan')
