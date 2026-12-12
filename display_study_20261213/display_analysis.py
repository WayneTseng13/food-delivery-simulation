"""
Analysis of the display-control study: tables, paired comparisons, figures.

    python display_analysis.py 20   -> results/display_analysis_r20.txt, figures
"""
import sys
import pickle

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from display_common import RESULTS

reps = int(sys.argv[1]) if len(sys.argv) > 1 else 20
D = pickle.load(open(f'{RESULTS}/display_study_r{reps}.pkl', 'rb'))
R = D['results']
META = D['meta']
LINES = []


def say(s=''):
    print(s)
    LINES.append(s)


def mean(key, k):
    return float(np.mean([x[k] for x in R[key]]))


def paired(a, b, k):
    """Mean and 95% CI half-width of (b - a), paired by replication."""
    d = np.array([y[k] - x[k] for x, y in zip(R[a], R[b])])
    return d.mean(), 1.96 * d.std(ddof=1) / np.sqrt(len(d))


COLS = [('conversion', 'conv', 3), ('revenue_per_arrival', '$/arr', 2), ('price_per_order', '$/ord', 2),
        ('leg_km', 'leg', 2), ('fulfil', 'fulfil', 2), ('assign_wait', 'wait', 2),
        ('utilization', 'util', 3), ('imm_rate', 'idle@arr', 3), ('cust_util_km', 'cust_u', 2),
        ('num_shown', 'shown', 1)]

say(f"Display-control study: {META['reps']} paired replications, {META['duration']:.0f} min runs, "
    f"{META['warmup']:.0f} min warm-up, u0 = {META['u0']:.3f}, epsilon = {META['eps']}")
for load in ('low', 'high'):
    say(f"\n== {load} load (driver every {META['loads'][load]:.0f} min)")
    say(f"{'display':14s} " + ' '.join(f'{c[1]:>8s}' for c in COLS))
    keys = [(load, 'full', None)] + [(load, 'radius', r) for r in META['radii']] + \
           [(load, 'value', r) for r in META['rhos']]
    for key in keys:
        name = 'full' if key[1] == 'full' else f"{key[1]}({key[2]})"
        vals = []
        for k, _, dp in COLS:
            v = mean(key, k) if k in R[key][0] else (10.0 if k == 'num_shown' else np.nan)
            vals.append(f'{v:8.{dp}f}')
        say(f"{name:14s} " + ' '.join(vals))
    say('max backlog slope (orders/min) in any cell: '
        f"{max(mean(k, 'backlog_slope') for k in keys):.4f}")

# ---- paired contrasts ----
say("\n== Paired differences (B minus A), mean +/- 95% CI")
CONTRASTS = [
    ('value(0) vs full', 'full', None, 'value', 0.0),
    ('radius(3) vs full', 'full', None, 'radius', 3.0),
    ('value(2) vs radius(1.5)  [same conversion]', 'radius', 1.5, 'value', 2.0),
    ('value(3) vs radius(2.5)', 'radius', 2.5, 'value', 3.0),
    ('value(12) vs radius(1.5)', 'radius', 1.5, 'value', 12.0),
    ('value(0) vs value(8)  [commercial minus operational]', 'value', 8.0, 'value', 0.0),
]
for load in ('low', 'high'):
    say(f"-- {load} load")
    for name, a1, a2, b1, b2 in CONTRASTS:
        a, b = (load, a1, a2), (load, b1, b2)
        parts = []
        for k, lab in [('conversion', 'conv'), ('revenue_per_arrival', '$/arr'), ('fulfil', 'fulfil'),
                       ('cust_util_km', 'cust_u')]:
            m, h = paired(a, b, k)
            parts.append(f"{lab} {m:+.3f}±{h:.3f}")
        say(f"  {name:52s} " + '  '.join(parts))

# ---- best rho under a delivery-time cap ----
say("\n== Highest-revenue display whose mean fulfillment time stays under a cap")
for cap in (12.0, 15.0, 18.0, 22.0):
    row = []
    for load in ('low', 'high'):
        cands = [k for k in R if k[0] == load and mean(k, 'fulfil') <= cap]
        if not cands:
            row.append(f"{load}: none")
            continue
        best = max(cands, key=lambda k: mean(k, 'revenue_per_arrival'))
        nm = 'full' if best[1] == 'full' else f"{best[1]}({best[2]})"
        row.append(f"{load}: {nm} ${mean(best, 'revenue_per_arrival'):.2f}, "
                   f"{mean(best, 'fulfil'):.1f} min, conv {mean(best, 'conversion'):.3f}")
    say(f"  cap {cap:4.0f} min -> " + ' | '.join(row))

# ---- marginal minutes per extra $ along the value family ----
say("\n== Value family: extra fulfillment minutes per extra $ of revenue per arrival (rho high -> low)")
for load in ('low', 'high'):
    pts = [(mean((load, 'value', r), 'revenue_per_arrival'), mean((load, 'value', r), 'fulfil'), r)
           for r in sorted(META['rhos'], reverse=True)]
    seg = []
    for (r1, f1, a), (r2, f2, b) in zip(pts, pts[1:]):
        if r2 - r1 > 1e-6:
            seg.append(f"{a}->{b}: {(f2 - f1) / (r2 - r1):.2f}")
    say(f"  {load}: " + ', '.join(seg))

with open(f'{RESULTS}/display_analysis_r{reps}.txt', 'w') as f:
    f.write('\n'.join(LINES) + '\n')

# ---- figures ----
plt.rcParams.update({'font.size': 9})
COL = {'radius': '#2a6fdb', 'value': '#d9480f', 'full': '#222222'}


def frontier_fig(ykey, ylabel, fname, xkey='fulfil', xlabel='Mean fulfillment time (min)'):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, load in zip(axes, ('low', 'high')):
        for fam, params in (('radius', META['radii']), ('value', META['rhos'])):
            xs = [mean((load, fam, p), xkey) for p in params]
            ys = [mean((load, fam, p), ykey) for p in params]
            ax.plot(xs, ys, '-o', color=COL[fam], ms=3.5,
                    label='radius rule (r km)' if fam == 'radius' else 'value-based (rho $/km)')
            for p, x, y in zip(params, xs, ys):
                if (fam == 'radius' and p in (1.5, 3.0, 5.0, 8.0)) or (fam == 'value' and p in (0.0, 2.0, 4.0, 12.0)):
                    ax.annotate(f"{p:g}", (x, y), textcoords='offset points', xytext=(4, 3),
                                fontsize=7, color=COL[fam])
        x0, y0 = mean((load, 'full', None), xkey), mean((load, 'full', None), ykey)
        ax.plot([x0], [y0], 's', color=COL['full'], label='show everything')
        ax.set_title(f"{load.capitalize()} load (driver every {META['loads'][load]:.0f} min)")
        ax.set_xlabel(xlabel)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel(ylabel)
    axes[0].legend(fontsize=7.5, loc='best')
    fig.tight_layout()
    fig.savefig(f'{RESULTS}/{fname}', dpi=200)
    plt.close(fig)


frontier_fig('revenue_per_arrival', 'Revenue per arriving customer ($)', 'fig_revenue_frontier.png')
frontier_fig('conversion', 'Share of customers who order', 'fig_conversion_frontier.png')
frontier_fig('cust_util_km', "Customer utility per arrival (km-equiv.)", 'fig_customer_frontier.png')
print('figures written')


# ---- RQ1 figure from the offline calibration ----
import json
from display_common import CALIBRATION_FILE
cal = json.load(open(CALIBRATION_FILE))
items = [('order_customer_first', 'Ordering:\ncustomer-first'), ('order_fleet', 'Ordering:\nfleet-best'),
         ('order_revenue', 'Ordering:\nrevenue-best'), ('radius_3.0', 'Assortment:\nradius 3 km'),
         ('radius_1.5', 'Assortment:\nradius 1.5 km'), ('value_0.0', 'Assortment:\nrevenue (rho=0)'),
         ('value_4.0', 'Assortment:\nvalue rho=4')]
fig, ax = plt.subplots(figsize=(8.5, 3.2))
xs = np.arange(len(items))
for i, (eps, colr) in enumerate([(0.0, '#7b2cbf'), (0.1, '#d9480f'), (0.3, '#f4a261')]):
    vals = [cal['levers'][f'conv0.9_eps{eps}'][k]['moved_share'] for k, _ in items]
    ax.bar(xs + (i - 1) * 0.26, vals, 0.26, color=colr, label=f'hidden visibility epsilon = {eps}')
ax.set_xticks(xs)
ax.set_xticklabels([lab for _, lab in items], fontsize=7.5)
ax.set_ylabel('Share of customers whose\nchoice the display changes')
ax.axvline(2.5, color='#999999', lw=0.8, ls='--')
ax.legend(fontsize=7.5)
ax.grid(axis='y', alpha=0.3)
fig.tight_layout()
fig.savefig(f'{RESULTS}/fig_lever_strength.png', dpi=200)
plt.close(fig)
print('lever figure written')
