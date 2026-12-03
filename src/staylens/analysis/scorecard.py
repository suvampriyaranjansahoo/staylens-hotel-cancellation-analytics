"""
Step 6: lever scorecard. Makes the choice of the single recommended lever explicit and challengeable.

Why this exists
  results/tables/q4_roadmap.csv shows the loyalty nudge (L4) with a LARGER potential impact than the OTA refund (L1).
  The recommendation still goes to L1, so the reasons have to be visible: how sure we are the lever works, whether the
  platform controls it, how fast it can be tested, and what can go wrong.

How to read the output
  * impact_score is DATA: it is the mid-case platform impact from q4_roadmap.csv, scaled to 1-5 (largest lever = 5).
  * confidence, controllability, testability and risk_score are ANALYST JUDGMENT (1 = poor, 5 = strong; risk_score 5 = low risk).
    The rationale for each score is written next to it below. They are inputs to argue about with stakeholders, not measurements.
  * The ranking is shown under three weight sets so a reader can see what would have to be believed for another lever to win.

Run (after intervention_sizing.py):  python -m staylens.analysis.scorecard
Needs results/tables/q4_roadmap.csv and config/scorecard_config.json (weights, judgments and reasons; edit there, not here).
Output: results/tables/q4_lever_scorecard.csv
"""
import json
import os
import numpy as np
import pandas as pd

from staylens.paths import ROOT
TAB = os.path.join(ROOT, 'results', 'tables')

CRITERIA = ['impact_score', 'confidence', 'controllability', 'testability', 'risk_score']
JUDGED = ['confidence', 'controllability', 'testability', 'risk_score']
CONFIG_PATH = os.path.join(ROOT, 'config', 'scorecard_config.json')


def load_config(path=CONFIG_PATH):
    """Weights and analyst judgments live in config/scorecard_config.json so they can be changed without touching code.
    Validated on load: every weight set sums to 1 and covers the five criteria; every judgment has 1-5 scores and a reason."""
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    for name, w in cfg['weight_sets'].items():
        if set(w) != set(CRITERIA): raise ValueError(f'weight set {name!r} must define exactly {CRITERIA}')
        if abs(sum(w.values()) - 1) > 1e-9: raise ValueError(f'weights for {name!r} must sum to 1')
    for key, j in cfg['judgment'].items():
        for c in JUDGED:
            if c not in j or not 1 <= j[c] <= 5: raise ValueError(f'judgment {key}.{c} must be a score from 1 to 5')
        if not str(j.get('why', '')).strip(): raise ValueError(f'judgment {key} needs a written reason ("why")')
    return cfg


_CFG = load_config()
WEIGHT_SETS = _CFG['weight_sets']
JUDGMENT = _CFG['judgment']


def impact_score(mid_pp):
    """1 to 5, proportional to the mid-case platform impact; the largest lever scores 5."""
    mid_pp = np.asarray(mid_pp, float)
    return 1 + 4 * mid_pp / mid_pp.max()


def build(roadmap, judgment=JUDGMENT, weight_sets=WEIGHT_SETS):
    for name, w in weight_sets.items():
        assert abs(sum(w.values()) - 1) < 1e-9, f'weights for {name} must sum to 1'
    r = roadmap.copy()
    r['key'] = r.lever.str.extract(r'^(L\d)')[0]
    assert set(r.key) == set(judgment), 'every lever in the roadmap needs a judgment entry (and the reverse)'
    out = pd.DataFrame({'lever': r.lever.str.replace(r'\s+', ' ', regex=True), 'key': r.key, 'n': r.n,
                        'rate': r.rate.round(4), 'benchmark_rate': r.benchmark_rate.round(4), 'impact_pp_mid': r.pp_mid.round(5)})
    out['impact_score'] = impact_score(r.pp_mid).round(2)
    for c in ['confidence', 'controllability', 'testability', 'risk_score']:
        out[c] = out.key.map(lambda k: judgment[k][c])
    for name, w in weight_sets.items():
        out[f'score_{name}'] = sum(out[c] * w[c] for c in CRITERIA).round(2)
        out[f'rank_{name}'] = out[f'score_{name}'].rank(ascending=False, method='min').astype(int)
    out['rationale'] = out.key.map(lambda k: judgment[k]['why'])
    return out.sort_values('rank_base').reset_index(drop=True)


def main():
    road = pd.read_csv(os.path.join(TAB, 'q4_roadmap.csv'))
    sc = build(road)
    sc.to_csv(os.path.join(TAB, 'q4_lever_scorecard.csv'), index=False)
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
    print(sc.drop(columns=['rationale', 'lever']).to_string(index=False))
    top = sc.iloc[0]
    print(f"\nTop lever under base weights: {top.key} (score {top.score_base}). "
          f"Top on impact alone: {sc.loc[sc.rank_impact_only.idxmin(), 'key']}.")


if __name__ == '__main__':
    main()
