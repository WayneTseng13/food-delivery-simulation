"""
Figures of the main study. Needs main_study.py and fewer_orders.py results.
Run: python ranked_feed_study_20270101/figures.py
"""
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

import settings as s
from main_analysis import column, load_results

Q = s.MAIN_Q
COLORS = {'low': '#257de0', 'high': '#f47230'}
INK, MUTED, GRID = '#191919', '#666666', '#e4e4e4'
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.edgecolor': MUTED, 'axes.labelcolor': INK, 'text.color': INK,
                     'xtick.color': MUTED, 'ytick.color': MUTED, 'font.family': 'DejaVu Sans'})
main = load_results(os.path.join(s.RESULTS, 'main'))
fewer = load_results(os.path.join(s.RESULTS, 'fewer_orders'))


def change(load, mode, theta, name):
    return column(main, load, Q, mode, theta, name) - column(main, load, Q, 'customer_first', 0.0, name)


def margin(x):
    return stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / len(x) ** 0.5


def save(fig, name):
    fig.savefig(os.path.join(s.RESULTS, name), dpi=200, facecolor='white')
    plt.close(fig)


def trade_off():
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(7.2, 8.4), sharex=True, height_ratios=[1.6, 1],
                                      layout='constrained')
    for ax, name, factor in ((top, 'fulfilment', 1), (bottom, 'conversion', 100)):
        ax.grid(color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for load in s.COURIER_INTERVALS:
            if name == 'conversion' and load == 'low':
                continue                                    # the two loads coincide here
            color = COLORS[load] if name == 'fulfilment' else INK
            rows = [(change(load, 'choice_aware', t, 'revenue'), factor * change(load, 'choice_aware', t, name))
                    for t in s.THETAS]
            x, y = [[v[i].mean() for v in rows] for i in (0, 1)]
            base = factor * column(main, load, Q, 'customer_first', 0.0, name).mean()
            label = f'{load.capitalize()} load (customer-first: {base:.1f} min)'
            ax.errorbar(x, y, yerr=[margin(v[1]) for v in rows], color=color, lw=2, marker='o', ms=7,
                        mec='white', mew=1.2, elinewidth=1.2, label=label)
            for mode, theta, marker in (('random', 0.0, 's'), ('greedy', s.GREEDY_THETA, '^')):
                a, b = change(load, mode, theta, 'revenue'), factor * change(load, mode, theta, name)
                ax.errorbar(a.mean(), b.mean(), yerr=margin(b), color=color, marker=marker, ms=8,
                            mfc='white', mew=1.6, elinewidth=1.2, ls='none')
                if mode == 'greedy' and load == 'low':
                    continue                                # the two markers overlap: one label
                offset = (-10, -3) if mode == 'greedy' else (8, -4)
                if mode == 'greedy' and name == 'fulfilment':
                    offset = (-16, -3)
                ax.annotate('random' if mode == 'random' else 'greedy, θ = 0.5', (a.mean(), b.mean()), offset,
                            textcoords='offset points', color=MUTED, fontsize=9,
                            ha='left' if offset[0] > 0 else 'right')
            if name == 'conversion' or load == 'high':
                for t, a, b in zip(s.THETAS, x, y):
                    down = name == 'fulfilment' and t <= 0.5
                    if name == 'fulfilment' and not down:
                        ax.annotate(f'θ = {t:g}', (a, b), (10, -9 if t < 1 else 3), textcoords='offset points',
                                    fontsize=9, color=MUTED)
                        continue
                    ax.annotate(f'θ = {t:g}', (a, b), (0, -18) if down else (6, 7), textcoords='offset points',
                                ha='center' if down else 'left', fontsize=9, color=MUTED)
        ax.axhline(0, color=MUTED, lw=1)
        ax.axvline(0, color=MUTED, lw=1)
        ax.plot(0, 0, 'D', color=INK, ms=7, zorder=5)
        ax.annotate('customer-first', (0, 0), (8, 7), textcoords='offset points', fontsize=9)
    top.set_ylabel('Change in fulfilment time (min)\nbelow 0 = faster')
    top.legend(frameon=False, loc='upper right', title='Choice-aware feed', alignment='left')
    top.set_ylim(-2.7, 3.6)
    bottom.set_ylabel('Change in customers who order\n(percentage points)')
    bottom.annotate('both loads give the same line', (0.02, 0.06), xycoords='axes fraction', color=MUTED, fontsize=9)
    bottom.set_ylim(-5, 1)
    bottom.set_xlabel('Change in revenue per arriving customer ($), compared with customer-first')
    bottom.set_xlim(-0.35, 2.45)
    save(fig, 'figure_trade_off.png')


def split():
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 4.4), sharey=True, layout='constrained')
    parts = (('Different restaurants chosen', '#257de0', -0.19), ('Fewer orders', '#00b894', 0.19))
    for ax, load in zip(axes, s.COURIER_INTERVALS):
        ax.grid(axis='y', color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        place = np.arange(len(s.THETAS))
        total = [change(load, 'choice_aware', t, 'fulfilment') for t in s.THETAS]
        less = [column(fewer, load, Q, 'fewer_orders', t, 'fulfilment')
                - column(main, load, Q, 'customer_first', 0.0, 'fulfilment') for t in s.THETAS]
        for (label, color, shift), values in zip(parts, ([a - b for a, b in zip(total, less)], less)):
            ax.bar(place + shift, [v.mean() for v in values], 0.35, color=color, label=label,
                   yerr=[margin(v) for v in values], error_kw=dict(elinewidth=1, ecolor=INK))
        ax.plot(place, [v.mean() for v in total], 'D', color=INK, ms=7, mec='white', label='Total change')
        ax.axhline(0, color=MUTED, lw=1)
        ax.set_xticks(place, [f'{t:g}' for t in s.THETAS])
        ax.set_xlabel('θ (0 = operational, 1 = commercial)')
        ax.set_title(f'{load.capitalize()} load', loc='left', fontsize=11)
    axes[0].set_ylabel('Change in fulfilment time against\ncustomer-first (min), below 0 = faster')
    axes[0].legend(frameon=False, loc='upper left', fontsize=9)
    save(fig, 'figure_time_split.png')


trade_off()
split()
