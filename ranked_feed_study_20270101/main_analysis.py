"""
Tables for the main study, fixed before any main result was seen.

Every difference is taken within a replication (same customers and couriers), then averaged.
'+/-' is the 95% margin of error (t distribution).

    1 steering     how much choice each feed moves compared with customer-first        (RQ1)
    2 trade-off    what choice-aware and greedy gain and cost against customer-first    (RQ2)
    3 gain split   platform value: customer-first -> greedy -> choice-aware             (RQ3)
    4 load         is the change in fulfilment time larger at high load than at low?

Run: python ranked_feed_study_20270101/main_analysis.py [<folder with the csv files>]
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats

import settings as s

# column, label, factor for display
TRADE_OFF = [('conversion', 'orders, pts', 100), ('revenue', 'revenue $', 1),
             ('courier_km', 'courier km', 1), ('fulfilment', 'fulfil min', 1),
             ('price', 'price $', 1), ('distance', 'rest. km', 1)]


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
    settings = [(load, q) for load in ('low', 'high') for q in (0.9, 0.75)
                if (load, q) in set(zip(data.index.get_level_values(0), data.index.get_level_values(1)))]
    out = [f'{data.index.get_level_values("replication").nunique()} replications per setting', '']
    theta_header = ' '.join(f'{"theta " + str(t):>16s}' for t in s.THETAS)

    out += ['1. Steering share, % of choices moved compared with customer-first',
            f'{"load":5s} {"q":>5s} {"random":>16s}   {"feed":13s} {theta_header}']
    for load, q in settings:
        for mode in ('greedy', 'choice_aware'):
            cells = [cell(100 * column(data, load, q, mode, t, 'steering')) for t in s.THETAS]
            out.append(f'{load:5s} {q:5.2f} {cell(100 * column(data, load, q, "random", 0.0, "steering"))}'
                       f'   {mode:13s} ' + ' '.join(cells))

    out += ['', '2. Trade-off: difference to customer-first (first line of each block: customer-first itself)']
    for load, q in settings:
        base = {name: column(data, load, q, 'customer_first', 0.0, name) for name, _, _ in TRADE_OFF}
        out += ['', f'{load} load, q = {q}',
                f'{"feed":13s} {"theta":>5s} ' + ' '.join(f'{label:>16s}' for _, label, _ in TRADE_OFF),
                f'{"customer_first":19s} ' + ' '.join(f'{k * base[name].mean():16.2f}' for name, _, k in TRADE_OFF)]
        for mode, thetas in (('random', [0.0]), ('greedy', s.THETAS), ('choice_aware', s.THETAS)):
            for t in thetas:
                cells = [cell(k * (column(data, load, q, mode, t, name) - base[name])) for name, _, k in TRADE_OFF]
                out.append(f'{mode:13s} {"" if mode == "random" else t:>5} ' + ' '.join(cells))

    out += ['', '3. Gain in platform value (0 to 100 points per arriving customer), judged at the same theta',
            f'{"load":5s} {"q":>5s} {"step":32s} {theta_header}']
    for load, q in settings:
        first = {t: value(data, load, q, 'customer_first', 0.0, t) for t in s.THETAS}
        greedy = {t: value(data, load, q, 'greedy', t, t) for t in s.THETAS}
        aware = {t: value(data, load, q, 'choice_aware', t, t) for t in s.THETAS}
        for label, a, b in (('customer-first to greedy', greedy, first), ('greedy to choice-aware', aware, greedy),
                            ('total: to choice-aware', aware, first)):
            out.append(f'{load:5s} {q:5.2f} {label:32s} ' + ' '.join(cell(a[t] - b[t]) for t in s.THETAS))

    out += ['', '4. Change in fulfilment time against customer-first (min): high load minus low load',
            f'{"q":>5s} {"feed":13s} {theta_header}']
    for q in (0.9, 0.75):
        if ('low', q) not in settings or ('high', q) not in settings:
            continue
        for mode in ('greedy', 'choice_aware'):
            change = {(load, t): column(data, load, q, mode, t, 'fulfilment')
                      - column(data, load, q, 'customer_first', 0.0, 'fulfilment')
                      for load in ('low', 'high') for t in s.THETAS}
            out.append(f'{q:5.2f} {mode:13s} ' + ' '.join(cell(change['high', t] - change['low', t]) for t in s.THETAS))
    return '\n'.join(out)


if __name__ == '__main__':
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(s.RESULTS, 'main')
    text = analyse(load_results(folder))
    print(text)
    if len(sys.argv) == 1:
        with open(os.path.join(s.RESULTS, 'main_tables.txt'), 'w') as f:
            f.write(text + '\n')
