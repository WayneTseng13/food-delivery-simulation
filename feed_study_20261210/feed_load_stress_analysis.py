"""
Analysis of the load stress test (6000-min runs, warm-up 1000).

Inputs: results/load_stress_study_r20_d6000_16.pkl  (8 feed policies at ratio 16)
        results/load_stress_anchor_r20_d6000_14_15.pkl  (none, customer_first at ratios 14, 15)
Run: python feed_load_stress_analysis.py -> results/load_stress_analysis.txt

In a deteriorating system the fulfillment time of delivered orders is a survivor average that
depends on run length, so the main measures here are the backlog growth rate, the backlog left
at the end, the share of orders never delivered, and throughput (deliveries per minute).
Demand is 1 order per minute.
"""
import os
import pickle
import numpy as np
from scipy import stats

from feed_common import HERE

S = pickle.load(open(os.path.join(HERE, 'results', 'load_stress_study_r20_d6000_16.pkl'), 'rb'))
A = pickle.load(open(os.path.join(HERE, 'results', 'load_stress_anchor_r20_d6000_14_15.pkl'), 'rb'))
ALL = {**S, **A}
METRICS = ['backlog_slope', 'backlog_end', 'undelivered', 'delivered_per_min', 'leg_km', 'pickup',
           'revenue', 'fulfil', 'assign_w3', 'utilization']


def arr(key, m):
    return np.array([s[m] for s in ALL[key]])


def ci(x):
    return x.mean(), stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


L = ["LOAD STRESS TEST: 6000-min runs, warm-up 1000, 20 paired reps, demand 1 order/min",
     "", "LEVELS (means; ± 95% CI for slope)"]
order = [(14.0, 'none', None), (14.0, 'customer_first', None), (15.0, 'none', None),
         (15.0, 'customer_first', None)] + sorted(S, key=lambda k: (str(k[1]), k[2] or 0))
for k in order:
    sl = ci(arr(k, 'backlog_slope'))
    grow = np.mean(arr(k, 'backlog_slope') > 0.005)
    L.append(f"  {str(k):30s} slope {sl[0]:+.4f}±{sl[1]:.4f}  growing reps {grow:.2f}  backlog_end "
             f"{arr(k, 'backlog_end').mean():6.1f}  undelivered {arr(k, 'undelivered').mean():.3f}  "
             f"thru {arr(k, 'delivered_per_min').mean():.4f}/min  leg {arr(k, 'leg_km').mean():.3f}  "
             f"pickup {arr(k, 'pickup').mean():5.2f}  price {arr(k, 'revenue').mean():.2f}  "
             f"fulfil* {arr(k, 'fulfil').mean():6.1f}")
L.append("  (* survivor average over delivered orders; not a steady-state quantity when slope > 0)")
L.append("")
L.append("PAIRED DIFFERENCES AT RATIO 16 (row minus reference)")
refs = [(16.0, 'none', None), (16.0, 'random', None), (16.0, 'customer_first', None)]
for ref in refs:
    L.append(f"  vs {ref[1]}")
    for k in sorted(S, key=lambda k: (str(k[1]), k[2] or 0)):
        if k == ref:
            continue
        parts = []
        for m, fmt in [('backlog_slope', '{:+.4f}±{:.4f}'), ('backlog_end', '{:+.1f}±{:.1f}'),
                       ('undelivered', '{:+.3f}±{:.3f}'), ('delivered_per_min', '{:+.4f}±{:.4f}'),
                       ('revenue', '{:+.2f}±{:.2f}')]:
            parts.append(f"{m} " + fmt.format(*ci(arr(k, m) - arr(ref, m))))
        L.append(f"    {str(k[1:]):22s} " + "  ".join(parts))
L.append("")

# supply equivalence: interpolate the 'none' policy's backlog slope over ratios 14, 15, 16
xs = np.array([14.0, 15.0, 16.0])
ys = np.array([arr((r, 'none', None), 'backlog_slope').mean() for r in xs])
L.append("SUPPLY EQUIVALENCE: ratio at which the no-position-effect system has the same backlog slope")
L.append("  none slope by ratio: " + "  ".join(f"{r:g}: {y:+.4f}" for r, y in zip(xs, ys)))
for k in sorted(S, key=lambda k: (str(k[1]), k[2] or 0)):
    y = arr(k, 'backlog_slope').mean()
    if ys.min() <= y <= ys.max():
        r_eq = np.interp(y, ys, xs)
        L.append(f"  {str(k[1:]):22s} slope {y:+.4f} ~ none at ratio {r_eq:.2f}  "
                 f"(= {16.0 / r_eq - 1:+.1%} driver supply)")
    else:
        L.append(f"  {str(k[1:]):22s} slope {y:+.4f} outside the anchored range")
txt = "\n".join(L)
print(txt)
open(os.path.join(HERE, 'results', 'load_stress_analysis.txt'), 'w').write(txt)
