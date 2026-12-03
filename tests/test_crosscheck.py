"""Independent cross-checks of the hand-written statistics (statsmodels is not a project dependency).

Each function in src/staylens/analysis/stats_core.py is compared with a DIFFERENT route to the same answer:
  logit_fit  -> closed-form 2x2 odds ratio and Woolf SE; scipy optimiser; finite-difference Hessian; scikit-learn if installed
  wilson     -> scipy.stats.binomtest(...).proportion_ci(method='wilson')
  n_per_arm  -> exact power of the two-proportion z-test; Monte-Carlo simulation; statsmodels if installed
  mde        -> consistency with n_per_arm on both sides of the returned value
The weather module has its own logistic fit (clipped, different ridge); it must agree with stats_core on the same data.
"""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, unittest, warnings
import numpy as np
from scipy import optimize
from scipy.stats import binomtest, norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from staylens.analysis import stats_core as sc      # noqa: E402
from staylens.weather import impact as wi           # noqa: E402


def make_data(seed=7, n=3000):
    rng = np.random.default_rng(seed)
    X = np.column_stack([rng.integers(0, 2, n), rng.normal(0, 1, n), rng.integers(0, 2, n)]).astype(float)
    eta = -1.2 + 0.7 * X[:, 0] + 0.4 * X[:, 1] - 0.5 * X[:, 2]
    y = (rng.random(n) < 1 / (1 + np.exp(-eta))).astype(float)
    return X, y


def nll_and_grad(b, A, y):
    z = A @ b
    nll = float(np.sum(np.logaddexp(0, z) - y * z))
    return nll, A.T @ (1 / (1 + np.exp(-z)) - y)


class TestLogit(unittest.TestCase):
    def test_single_binary_predictor_matches_closed_form_odds_ratio_and_woolf_se(self):
        a, b_, c, d = 120, 380, 80, 420            # exposed: 120 events / 380 non-events; reference: 80 / 420
        x = np.r_[np.ones(a + b_), np.zeros(c + d)]
        y = np.r_[np.ones(a), np.zeros(b_), np.ones(c), np.zeros(d)]
        coef, se, _ = sc.logit_fit(x.reshape(-1, 1), y)
        self.assertAlmostEqual(coef[1], np.log(a * d / (b_ * c)), places=6)
        self.assertAlmostEqual(se[1], np.sqrt(1 / a + 1 / b_ + 1 / c + 1 / d), places=6)

    def test_coefficients_match_a_general_purpose_optimiser(self):
        X, y = make_data()
        coef, _, ll = sc.logit_fit(X, y)
        A = np.column_stack([np.ones(len(X)), X])
        res = optimize.minimize(lambda b: nll_and_grad(b, A, y), np.zeros(A.shape[1]), jac=True, method='BFGS', options={'gtol': 1e-9})
        self.assertTrue(res.success or res.status == 2)
        np.testing.assert_allclose(coef, res.x, atol=1e-4)
        self.assertAlmostEqual(ll, -res.fun, places=3)

    def test_standard_errors_match_finite_difference_hessian(self):
        X, y = make_data(seed=11)
        coef, se, _ = sc.logit_fit(X, y)
        A = np.column_stack([np.ones(len(X)), X]); k = len(coef); h = 1e-5; H = np.zeros((k, k))
        for j in range(k):
            e = np.zeros(k); e[j] = h
            H[:, j] = (nll_and_grad(coef + e, A, y)[1] - nll_and_grad(coef - e, A, y)[1]) / (2 * h)
        np.testing.assert_allclose(se, np.sqrt(np.diag(np.linalg.inv((H + H.T) / 2))), rtol=1e-3)

    def test_matches_scikit_learn_when_installed(self):
        try:
            from sklearn.linear_model import LogisticRegression
        except ImportError:
            self.skipTest('scikit-learn not installed')
        X, y = make_data(seed=3)
        coef, _, _ = sc.logit_fit(X, y)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')          # `penalty=None` is deprecated in newer scikit-learn but is the portable spelling
            m = LogisticRegression(penalty=None, tol=1e-10, max_iter=1000).fit(X, y)
        np.testing.assert_allclose(coef, np.r_[m.intercept_, m.coef_.ravel()], atol=1e-3)

    def test_weather_module_logit_agrees_with_stats_core(self):
        X, y = make_data(seed=5)
        b1, se1, ll1 = sc.logit_fit(X, y); b2, se2, ll2 = wi.logit_fit(X, y)
        np.testing.assert_allclose(b1, b2, atol=1e-4); np.testing.assert_allclose(se1, se2, rtol=1e-3)
        self.assertAlmostEqual(ll1, ll2, places=3)

    def test_statsmodels_agrees_when_installed(self):
        try:
            import statsmodels.api as sm
        except ImportError:
            self.skipTest('statsmodels not installed (not a project dependency)')
        X, y = make_data(seed=9)
        r = sm.Logit(y, sm.add_constant(X)).fit(disp=0)
        coef, se, _ = sc.logit_fit(X, y)
        np.testing.assert_allclose(coef, r.params, atol=1e-4); np.testing.assert_allclose(se, r.bse, rtol=1e-3)


class TestWilson(unittest.TestCase):
    def test_matches_scipy_wilson_interval(self):
        for k, n in [(0, 40), (1, 40), (20, 40), (39, 40), (40, 40), (339, 1264), (88, 203), (2234, 11661)]:
            lo, hi = sc.wilson(k, n)
            ref = binomtest(k, n).proportion_ci(confidence_level=0.95, method='wilson')
            self.assertAlmostEqual(lo, ref.low, delta=2e-4, msg=f'{k}/{n}'); self.assertAlmostEqual(hi, ref.high, delta=2e-4, msg=f'{k}/{n}')


def exact_power(p1, p2, n, alpha=.05):
    """Power of the two-sided pooled two-proportion z-test with n per arm (normal approximation, both tails)."""
    pb = (p1 + p2) / 2; se0 = np.sqrt(2 * pb * (1 - pb) / n); se1 = np.sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / n)
    za = norm.ppf(1 - alpha / 2); d = abs(p1 - p2)
    return norm.cdf((d - za * se0) / se1) + norm.cdf((-d - za * se0) / se1)


class TestPower(unittest.TestCase):
    CASES = [(.268, .228), (.268, .201), (.433, .30), (.19, .17), (.5, .4)]

    def test_n_per_arm_is_the_smallest_n_reaching_80_percent_power(self):
        for p1, p2 in self.CASES:
            n = sc.n_per_arm(p1, p2)
            self.assertGreaterEqual(exact_power(p1, p2, n), .8 - 1e-9, (p1, p2, n))
            self.assertLess(exact_power(p1, p2, n - 1), .8, (p1, p2, n))

    def test_monte_carlo_simulation_reaches_target_power(self):
        rng = np.random.default_rng(2024)
        for p1, p2 in [(.268, .228), (.433, .30)]:
            n = sc.n_per_arm(p1, p2); reps = 20000
            k1, k2 = rng.binomial(n, p1, reps), rng.binomial(n, p2, reps)
            pb = (k1 + k2) / (2 * n); z = (k1 / n - k2 / n) / np.sqrt(2 * pb * (1 - pb) / n)
            self.assertAlmostEqual((np.abs(z) > norm.ppf(.975)).mean(), .80, delta=.02, msg=f'{p1} vs {p2}')

    def test_type_one_error_is_five_percent_under_the_null(self):
        rng = np.random.default_rng(5); n, p, reps = 1000, .25, 20000
        k1, k2 = rng.binomial(n, p, reps), rng.binomial(n, p, reps)
        pb = (k1 + k2) / (2 * n); z = (k1 / n - k2 / n) / np.sqrt(2 * pb * (1 - pb) / n)
        self.assertAlmostEqual((np.abs(z) > norm.ppf(.975)).mean(), .05, delta=.01)

    def test_mde_brackets_the_required_sample_size(self):
        for p1, n in [(.268, 1000), (.433, 100), (.268, 5000)]:
            d = sc.mde(p1, n)
            self.assertLessEqual(sc.n_per_arm(p1, p1 - d), n)              # this drop is detectable with n per arm
            if d > .005 + 1e-9:
                self.assertGreater(sc.n_per_arm(p1, p1 - (d - .005)), n)   # the next smaller step on the grid is not

    def test_statsmodels_agrees_when_installed(self):
        try:
            from statsmodels.stats.power import NormalIndPower
            from statsmodels.stats.proportion import proportion_effectsize
        except ImportError:
            self.skipTest('statsmodels not installed (not a project dependency)')
        for p1, p2 in self.CASES:
            ref = NormalIndPower().solve_power(proportion_effectsize(p1, p2), power=.8, alpha=.05, ratio=1, alternative='two-sided')
            self.assertAlmostEqual(sc.n_per_arm(p1, p2) / ref, 1.0, delta=.05, msg=f'{p1} vs {p2}')


if __name__ == '__main__':
    unittest.main()
