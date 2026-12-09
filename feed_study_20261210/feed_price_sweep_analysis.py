"""
Analysis of the price-sensitivity sweep (results/price_sweep_r20.pkl).
Paired differences (same replication seeds across cells within a level and ratio), mean ± 95% CI.

Run: python feed_price_sweep_analysis.py  -> results/price_sweep_analysis_r20.txt
"""
import os
import pickle
import numpy as np
from scipy import stats

from feed_common import HERE, RATIOS

d = pickle.load(open(os.path.join(HERE, 'results', 'price_sweep_r20.pkl'), 'rb'))
R, META, REPS = d['results'], d['meta'], d['reps']
SHARES = sorted(META)


def arr(share, ratio, feed, lam, m):
    return np.array([s[m] for s in R[(share, ratio, feed, lam)]])


def ci(x):
    return x.mean(), stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


def diff(share, ratio, a, b, m):
    return ci(arr(share, ratio, *a, m) - arr(share, ratio, *b, m))


NONE, RND, CF = ('none', None), ('random', None), ('customer_first', None)
OG, OA, BA = ('greedy', 0.0), ('aware', 0.0), ('aware', 0.15)
CG, CA = ('greedy', 1000.0), ('aware', 1000.0)

L = [f"PRICE-SENSITIVITY SWEEP ({REPS} paired reps; beta recalibrated to 40% nearest at every level)"]
for s in SHARES:
    g, b = META[s]['gamma'], META[s]['beta']
    L.append(f"  {s:.0%} choose the $10-cheaper option: gamma {g:.4f}, beta {b:.4f}, $10 = {10 * g / b:.2f} km")
L.append("")
L.append("STEADY STATE CHECK: largest |mean backlog slope| per level and ratio")
for s in SHARES:
    for r in RATIOS:
        sl = max(abs(np.mean([x['backlog_slope'] for x in R[k]])) for k in R if k[0] == s and k[1] == r)
        dl = min(min(x['delivered'] for x in R[k]) for k in R if k[0] == s and k[1] == r)
        L.append(f"  {s:.0%} ratio {r:g}: max|slope| {sl:.4f}, min delivered share {dl:.3f}")
L.append("")

rows = [('O-greedy vs none        ', OG, NONE), ('O-greedy vs random      ', OG, RND),
        ('customer-first vs random', CF, RND),
        ('O-greedy vs cust-first  ', OG, CF), ('O-aware vs cust-first   ', OA, CF),
        ('blend aware(.15) vs CF  ', BA, CF),
        ('C-greedy vs cust-first  ', CG, CF), ('C-aware vs cust-first   ', CA, CF),
        ('C-greedy vs random      ', CG, RND), ('C-greedy vs none        ', CG, NONE)]
for r in RATIOS:
    L.append(f"RATIO {r:g}: Δfulfil min | Δleg km | Δprice $   (row minus reference)")
    for name, a, b in rows:
        line = f"  {name}"
        for s in SHARES:
            f = diff(s, r, a, b, 'fulfil')
            k = diff(s, r, a, b, 'leg_km')
            p = diff(s, r, a, b, 'revenue')
            line += f" | {s:.0%}: {f[0]:+.2f}±{f[1]:.2f} {k[0]:+.3f} {p[0]:+.2f}"
        L.append(line)
    L.append("  levels (fulfil of customer-first, min): " +
             "  ".join(f"{s:.0%} {arr(s, r, *CF, 'fulfil').mean():.2f}" for s in SHARES))
    L.append("")

L.append("customer utility (km-equivalent, -leg - (gamma/beta)*price) of commercial vs customer-first, ratio 7")
for s in SHARES:
    g, b = META[s]['gamma'], META[s]['beta']
    u = lambda k: -arr(s, 7.0, *k, 'leg_km') - (g / b) * arr(s, 7.0, *k, 'revenue')
    L.append(f"  {s:.0%}: C-greedy {np.mean(u(CG) - u(CF)):+.3f}, O-greedy {np.mean(u(OG) - u(CF)):+.3f}")

txt = "\n".join(L)
print(txt)
open(os.path.join(HERE, 'results', f'price_sweep_analysis_r{REPS}.txt'), 'w').write(txt)
