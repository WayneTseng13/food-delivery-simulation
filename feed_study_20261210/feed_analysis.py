"""
Analysis of feed_study.py results.

  Gate   realized choice behaviour under none / random / customer_first vs the offline
         references in calibration_results.json (P(nearest), price, leg, demand shares).
  Table  per load, every policy: means with 95% CI half-widths over replications.
  RQ1    operational ordering (greedy/aware at lambda=0) vs random and customer-first (paired).
  RQ2    revenue-fulfillment frontier over lambda for greedy and aware (paired vs customer-first).
  RQ3    aware vs greedy: paired at equal lambda, and at matched revenue (bootstrap over reps).
  Steady checks: delivered share, backlog slope.

Run:  python feed_analysis.py [reps]  -> results/feed_analysis_r{reps}.txt and figures
"""
import os
import sys
import json
import pickle
import numpy as np
from scipy import stats
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'results')
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 100
blob = pickle.load(open(os.path.join(OUT, f'feed_study_results_r{REPS}.pkl'), 'rb'))
R, META = blob['results'], blob['meta']
CAL = json.load(open(os.path.join(OUT, 'calibration_results.json')))
LAMS = META['lambdas']
RATIOS = META['ratios']
lines = []


def say(s=''):
    print(s)
    lines.append(s)


def arr(key, m):
    return np.array([s[m] for s in R[key]], dtype=float)


def ci(x):
    x = x[~np.isnan(x)]
    return x.mean(), stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


def fmt(x, nd=2):
    m, h = ci(x)
    return f"{m:+.{nd}f}±{h:.{nd}f}"


def lam_name(lam):
    return 'inf' if lam >= 1000 else f"{lam:g}"


POLICIES = [('none', None), ('random', None), ('customer_first', None)] + \
           [(p, l) for l in LAMS for p in ('greedy', 'aware')]


def label(p, l):
    return p if l is None else f"{p}(λ={lam_name(l)})"


# ---------------- gate ----------------
say(f"FEED STUDY ANALYSIS  ({REPS} paired replications per cell, beta={META['beta']:.4f}, gamma={META['gamma']})")
say("=" * 100)
say("GATE: realized choice behaviour vs offline references (mean over all reps and both loads; ±95% CI)")
ref = CAL['references']
offline_name = {'none': 'none', 'random': 'random_feed', 'customer_first': 'customer_first'}
gate_ok = True
for pol in ('none', 'random', 'customer_first'):
    r = ref[offline_name[pol]]
    for m, offk in (('p_nearest', 'p_nearest'), ('revenue', 'avg_price'), ('leg_km', 'mean_leg')):
        x = np.concatenate([arr((ratio, pol, None), m) for ratio in RATIOS])
        mm, h = ci(x)
        z = (mm - r[offk]) / (h / 1.96)
        flag = 'OK' if abs(z) < 3 else 'CHECK'
        gate_ok &= flag == 'OK'
        say(f"  {pol:15} {m:10} sim {mm:7.4f} ±{h:.4f} | offline {r[offk]:7.4f} | z={z:+5.2f} {flag}")
    # demand shares
    worst = 0
    for rid, sh in r['shares'].items():
        x = np.concatenate([np.array([s['shares'][rid] for s in R[(ratio, pol, None)]]) for ratio in RATIOS])
        mm, h = ci(x)
        worst = max(worst, abs((mm - sh) / (h / 1.96)))
    gate_ok &= worst < 3.5
    say(f"  {pol:15} demand shares: largest |z| over 10 restaurants = {worst:.2f}")
say(f"GATE {'PASSED' if gate_ok else 'NEEDS ATTENTION'}")

# ---------------- steady state ----------------
say("\nSTEADY STATE: delivered share (min over reps) and backlog slope (orders/min, mean)")
for ratio in RATIOS:
    worst_del = min(arr((ratio, p, l), 'delivered').min() for p, l in POLICIES)
    worst_slope = max(abs(arr((ratio, p, l), 'backlog_slope').mean()) for p, l in POLICIES)
    say(f"  ratio {ratio:g}: min delivered share {worst_del:.3f}; largest |mean backlog slope| {worst_slope:.4f}")

# ---------------- main table ----------------
metrics = [('fulfil', 'fulfil min'), ('assign', 'wait min'), ('pickup', 'pickup min'), ('leg_km', 'leg km'),
           ('revenue', 'price $'), ('p_nearest', 'P(near)'), ('utilization', 'util'),
           ('cust_util_km', 'cust util'), ('imm_rate', 'idle drv')]
for ratio in RATIOS:
    say(f"\nTABLE: ratio {ratio:g} (driver every {ratio:g} min). Means; 95% CI half-width in brackets for fulfil and price.")
    say(f"  {'policy':22}" + "".join(f"{h:>12}" for _, h in metrics) + f"{'pos1':>7}{'pos2':>6}{'pos3':>6}{'pos4':>6}{'off':>6}{'top=gr':>8}")
    for p, l in POLICIES:
        key = (ratio, p, l)
        row = f"  {label(p, l):22}"
        for m, _ in metrics:
            mm, h = ci(arr(key, m))
            row += f"{mm:8.3f}" + (f"[{h:.2f}]" if m in ('fulfil', 'revenue') else "    ")
        if p != 'none':
            row += "".join(f"{arr(key, c).mean():6.2f}" for c in ('pos1', 'pos2', 'pos3', 'pos4', 'pos_none'))
            row += f"{arr(key, 'top_agree').mean():8.2f}"
        say(row)


# ---------------- RQ1 ----------------
def paired(ka, kb, m):
    return arr(ka, m) - arr(kb, m)


say("\nRQ1  Does feed order matter for the fleet? Paired differences (row minus reference), mean±95% CI")
for ratio in RATIOS:
    say(f"  ratio {ratio:g}")
    for refp in ('random', 'customer_first'):
        kr = (ratio, refp, None)
        for p, l in [('none', None), ('customer_first', None), ('greedy', 0.0), ('aware', 0.0)]:
            if p == refp:
                continue
            k = (ratio, p, l)
            say(f"    {label(p, l):16} vs {refp:15}: fulfil {fmt(paired(k, kr, 'fulfil'))} min | wait {fmt(paired(k, kr, 'assign'))} | "
                f"leg {fmt(paired(k, kr, 'leg_km'), 3)} km | price {fmt(paired(k, kr, 'revenue'))} $")

# ---------------- RQ2 ----------------
say("\nRQ2  Revenue-fulfillment frontier, paired vs customer_first: Δprice $/order, Δfulfil min (mean±CI)")
front = {}
for ratio in RATIOS:
    kr = (ratio, 'customer_first', None)
    say(f"  ratio {ratio:g}")
    for p in ('greedy', 'aware'):
        pts = []
        for l in LAMS:
            k = (ratio, p, l)
            dr, df = paired(k, kr, 'revenue'), paired(k, kr, 'fulfil')
            pts.append((dr.mean(), df.mean()))
            say(f"    {label(p, l):18} Δprice {fmt(dr)}  Δfulfil {fmt(df)}  Δleg {fmt(paired(k, kr, 'leg_km'), 3)}  Δcust_util {fmt(paired(k, kr, 'cust_util_km'), 3)} km-eq")
        front[(ratio, p)] = pts
        # marginal fulfillment cost per $ between consecutive lambdas
        marg = [(pts[i + 1][1] - pts[i][1]) / (pts[i + 1][0] - pts[i][0]) if pts[i + 1][0] != pts[i][0] else np.nan
                for i in range(len(pts) - 1)]
        say(f"    {p}: marginal Δfulfil per extra $ of price, between consecutive λ: " + ", ".join(f"{x:+.2f}" for x in marg))

# ---------------- RQ3 ----------------
say("\nRQ3a  aware minus greedy at the same λ (paired): Δfulfil min, Δprice $, Δleg km")
for ratio in RATIOS:
    for l in LAMS:
        ka, kg = (ratio, 'aware', l), (ratio, 'greedy', l)
        say(f"  ratio {ratio:g} λ={lam_name(l):>4}: fulfil {fmt(paired(ka, kg, 'fulfil'))}  price {fmt(paired(ka, kg, 'revenue'))}  "
            f"leg {fmt(paired(ka, kg, 'leg_km'), 3)}  top-1 agreement {arr(ka, 'top_agree').mean():.2f}  full agreement {arr(ka, 'rank_agree').mean():.2f}")


def interp_fulfil(rev_pts, ful_pts, target):
    """Fulfil at revenue `target` along the lambda path (linear interpolation between adjacent λ);
    nan if target outside the path's revenue range."""
    order = np.argsort(rev_pts)
    r, f = np.array(rev_pts)[order], np.array(ful_pts)[order]
    if target < r[0] or target > r[-1]:
        return np.nan
    return float(np.interp(target, r, f))


say("\nRQ3b  aware minus greedy at MATCHED revenue (fulfil interpolated along each λ path; bootstrap 2000 over reps)")
rng = np.random.default_rng(0)
for ratio in RATIOS:
    kr = (ratio, 'customer_first', None)
    rev = {p: np.stack([arr((ratio, p, l), 'revenue') for l in LAMS]) for p in ('greedy', 'aware')}
    ful = {p: np.stack([arr((ratio, p, l), 'fulfil') for l in LAMS]) for p in ('greedy', 'aware')}
    for li in (1, 2, 3):
        target_full = rev['greedy'][li].mean()
        diffs = []
        for _ in range(2000):
            ix = rng.integers(0, REPS, REPS)
            t = rev['greedy'][li][ix].mean()
            fa = interp_fulfil(rev['aware'][:, ix].mean(1), ful['aware'][:, ix].mean(1), t)
            fg = ful['greedy'][li][ix].mean()
            diffs.append(fa - fg)
        diffs = np.array(diffs)
        lo, hi = np.nanpercentile(diffs, [2.5, 97.5])
        say(f"  ratio {ratio:g}, revenue of greedy(λ={lam_name(LAMS[li])}) = ${target_full:.2f}: "
            f"aware − greedy fulfil = {np.nanmean(diffs):+.3f} min  [95% {lo:+.3f}, {hi:+.3f}]")
    maxg, maxa = rev['greedy'].mean(1).max(), rev['aware'].mean(1).max()
    say(f"  ratio {ratio:g}: max revenue greedy ${maxg:.2f}, aware ${maxa:.2f}; "
        f"paired Δ at λ=inf {fmt(paired((ratio, 'aware', 1000.0), (ratio, 'greedy', 1000.0), 'revenue'))} $")

with open(os.path.join(OUT, f'feed_analysis_r{REPS}.txt'), 'w') as f:
    f.write("\n".join(lines) + "\n")

# ---------------- figures ----------------
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=False)
for ax, ratio in zip(axes, RATIOS):
    kr = (ratio, 'customer_first', None)
    for p, c, mk in (('greedy', '#d95f02', 'o'), ('aware', '#1b9e77', 's')):
        x = [paired((ratio, p, l), kr, 'revenue').mean() for l in LAMS]
        y = [paired((ratio, p, l), kr, 'fulfil').mean() for l in LAMS]
        ax.plot(x, y, marker=mk, color=c, label=p)
        for xi, yi, l in zip(x, y, LAMS):
            ax.annotate(lam_name(l), (xi, yi), textcoords='offset points', xytext=(4, 4), fontsize=7, color=c)
    xr = paired((ratio, 'random', None), kr, 'revenue').mean()
    yr = paired((ratio, 'random', None), kr, 'fulfil').mean()
    ax.scatter([0, xr], [0, yr], color='k', zorder=5)
    ax.annotate('customer-first', (0, 0), textcoords='offset points', xytext=(4, -10), fontsize=7)
    ax.annotate('random', (xr, yr), textcoords='offset points', xytext=(4, -10), fontsize=7)
    ax.axhline(0, color='grey', lw=0.5)
    ax.set_title(f"Driver every {ratio:g} min ({'lighter' if ratio == min(RATIOS) else 'heavier'} load)")
    ax.set_xlabel("Δ average price per order vs customer-first ($)")
    ax.set_ylabel("Δ fulfillment time vs customer-first (min)")
    ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(os.path.join(OUT, f'frontier_r{REPS}.png'), dpi=150)

fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
for ax, ratio in zip(axes, RATIOS):
    kr = (ratio, 'random', None)
    names, vals, errs = [], [], []
    for p, l in [('none', None), ('customer_first', None), ('greedy', 0.0), ('aware', 0.0)]:
        m, h = ci(paired((ratio, p, l), kr, 'fulfil'))
        names.append(label(p, l).replace('(λ=0)', '\n(λ=0)').replace('none', 'no position\neffects'))
        vals.append(m)
        errs.append(h)
    ax.bar(range(len(vals)), vals, yerr=errs, capsize=3, color=['#bbbbbb', '#7570b3', '#d95f02', '#1b9e77'])
    ax.axhline(0, color='k', lw=0.6)
    ax.set_xticks(range(len(vals)))
    ax.set_xticklabels(names, fontsize=8)
    ax.set_ylabel("Δ fulfillment time vs random feed (min)")
    ax.set_title(f"Driver every {ratio:g} min (paired, 95% CI)")
fig.tight_layout()
fig.savefig(os.path.join(OUT, f'operational_r{REPS}.png'), dpi=150)
print("figures written")
