"""
Tables for the main study, fixed before any main result was seen.

Every difference is taken within a replication (same customers and couriers), then averaged.
'+/-' is the 95% margin of error (t distribution).

Main study
    1 steering     how much choice each feed moves compared with customer-first        (RQ1)
    2 trade-off    what choice-aware gains and costs against customer-first            (RQ2)
    3 load         is the change in fulfilment time larger at high load than at low?
Sub-study
    4 greedy       customer-first, greedy and choice-aware at one theta                (RQ3)

Run: python ranked_feed_study_20270101/main_analysis.py [<folder with the csv files>]
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats

import settings as s

# column, label, factor for display. Fulfilment = wait (until a courier is assigned) + travel
# (pickup drive and delivery drive; a pair also includes the other order's stop).
TRADE_OFF = [('conversion', 'orders, pts', 100), ('revenue', 'revenue $', 1),
             ('courier_km', 'courier km', 1), ('fulfilment', 'fulfil min', 1),
             ('wait', 'wait min', 1), ('travel', 'travel min', 1), ('price', 'price $', 1), ('distance', 'rest. km', 1)]


def load_results(folder):
    frames = [pd.read_csv(os.path.join(folder, name)) for name in sorted(os.listdir(folder))
              if name.endswith('.csv')]
    return pd.concat(frames).set_index(['load', 'q', 'mode', 'theta', 'replication']).sort_index()


def column(data, load, q, mode, theta, name):
    # one value per replication, in replication order
    return data.loc[(load, q, mode, theta), name].to_numpy()


def value(data, load, q, mode, theta, judged_at):
    # platform value per arriving customer, scored with weight `judged_at`
    closeness = column(data, load, q, mode, theta, 'closeness')
    revenue = 100 * column(data, load, q, mode, theta, 'revenue') / s.PRICE_HIGH
    return (1 - judged_at) * closeness + judged_at * revenue


def cell(x):
    margin = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / len(x) ** 0.5
    return f'{x.mean():+8.2f} +/-{margin:5.2f}'


def analyse(data):
    present = set(zip(data.index.get_level_values('load'), data.index.get_level_values('q')))
    settings = [(load, q) for load in s.COURIER_INTERVALS for q in s.U0 if (load, q) in present]
    out = [f'{data.index.get_level_values("replication").nunique()} replications per setting', '']
    theta_header = ' '.join(f'{"theta " + str(t):>16s}' for t in s.THETAS)

    out += ['1. Steering share, % of choices moved compared with customer-first',
            f'{"load":5s} {"q":>5s} {"random":>16s} {theta_header}']
    for load, q in settings:
        cells = [cell(100 * column(data, load, q, 'random', 0.0, 'steering'))]
        cells += [cell(100 * column(data, load, q, 'choice_aware', t, 'steering')) for t in s.THETAS]
        out.append(f'{load:5s} {q:5.2f} ' + ' '.join(cells))

    out += ['', '2. Trade-off: difference to customer-first (first line of each block: customer-first itself)',
            '   value = platform value per arriving customer, 0 to 100, judged at the same theta']
    for load, q in settings:
        base = {name: column(data, load, q, 'customer_first', 0.0, name) for name, _, _ in TRADE_OFF}
        out += ['', f'{load} load, q = {q}',
                f'{"feed":13s} {"theta":>5s} ' + ' '.join(f'{label:>16s}' for _, label, _ in TRADE_OFF)
                + f' {"value":>16s}',
                f'{"customer_first":19s} ' + ' '.join(f'{k * base[name].mean():16.2f}' for name, _, k in TRADE_OFF)]
        for mode, t in [('random', '')] + [('choice_aware', t) for t in s.THETAS]:
            key = 0.0 if mode == 'random' else t
            cells = [cell(k * (column(data, load, q, mode, key, name) - base[name])) for name, _, k in TRADE_OFF]
            if mode == 'choice_aware':
                cells.append(cell(value(data, load, q, mode, t, t) - value(data, load, q, 'customer_first', 0.0, t)))
            out.append(f'{mode:13s} {t:>5} ' + ' '.join(cells))

    out += ['', '3. Change in fulfilment time against customer-first (min): high load minus low load',
            f'{"q":>5s} {theta_header}']
    for q in s.U0:
        if ('low', q) in settings and ('high', q) in settings:
            change = {(load, t): column(data, load, q, 'choice_aware', t, 'fulfilment')
                      - column(data, load, q, 'customer_first', 0.0, 'fulfilment')
                      for load in s.COURIER_INTERVALS for t in s.THETAS}
            out.append(f'{q:5.2f} ' + ' '.join(cell(change['high', t] - change['low', t]) for t in s.THETAS))

    g = s.GREEDY_THETA
    shown = TRADE_OFF[:4]
    out += ['', f'4. Sub-study, theta = {g}: what ignoring customer choice costs',
            f'{"load":5s} {"q":>5s} {"step":30s} ' + ' '.join(f'{label:>16s}' for _, label, _ in shown)
            + f' {"value":>16s}']
    for load, q in settings:
        feeds = {'customer-first': ('customer_first', 0.0), 'greedy': ('greedy', g), 'choice-aware': ('choice_aware', g)}
        for a, b in (('customer-first', 'greedy'), ('greedy', 'choice-aware'), ('customer-first', 'choice-aware')):
            cells = [cell(k * (column(data, load, q, *feeds[b], name) - column(data, load, q, *feeds[a], name)))
                     for name, _, k in shown]
            cells.append(cell(value(data, load, q, *feeds[b], g) - value(data, load, q, *feeds[a], g)))
            out.append(f'{load:5s} {q:5.2f} {a + " to " + b:30s} ' + ' '.join(cells))
    return '\n'.join(out)


if __name__ == '__main__':
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(s.RESULTS, 'main')
    text = analyse(load_results(folder))
    print(text)
    if len(sys.argv) == 1:
        with open(os.path.join(s.RESULTS, 'main_tables.txt'), 'w') as f:
            f.write(text + '\n')
