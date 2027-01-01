"""
Main study and the greedy sub-study, at low and high load, with one attention curve (q = 0.85).

Main study: random, customer-first, and choice-aware at five values of theta (7 feeds).
Sub-study:  greedy at theta 0.5 only, to show what ignoring customer choice costs. It is
            compared with customer-first and choice-aware from the main study.

Replication r uses the same customers and couriers in every setting, so policies are compared
replication by replication. Results are saved after each load and curve, one row per replication.
A file that is already complete is skipped, so an interrupted study can be continued.

Run: python ranked_feed_study_20270101/main_study.py <replications> [<low|high> <q>]
     DURATION and WARMUP are fixed below; --out <folder> saves somewhere else (for tests).
"""
import csv
import os
import sys
import time
from multiprocessing import Pool

import metrics
import settings as s

DURATION, WARMUP = 4000, 1000
MAIN_FEEDS = [('random', 0.0), ('customer_first', 0.0)] + [('choice_aware', t) for t in s.THETAS]
FEEDS = MAIN_FEEDS + [('greedy', s.GREEDY_THETA)]


def run(task):
    load, q, mode, theta, replication, duration, warmup = task
    config = s.make_config(mode, q, s.COURIER_INTERVALS[load], theta)
    row = dict(load=load, q=q, mode=mode, theta=theta, replication=replication)
    row.update(metrics.summarise(metrics.run_replication(config, replication, duration), warmup))
    return row


def run_block(load, q, replications, folder, duration=DURATION, warmup=WARMUP):
    path = os.path.join(folder, f'{load}_q{q}.csv')
    expected = len(FEEDS) * replications
    if os.path.exists(path):
        with open(path) as f:
            if sum(1 for _ in f) - 1 == expected:
                print(f'{path}: already complete, skipped')
                return
    start = time.time()
    tasks = [(load, q, mode, theta, r, duration, warmup)
             for r in range(replications) for mode, theta in FEEDS]
    with Pool(4) as pool:
        rows = pool.map(run, tasks, chunksize=1)
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'{path}: {len(rows)} rows in {time.time() - start:.0f} s')


if __name__ == '__main__':
    args = sys.argv[1:]
    folder = os.path.join(s.RESULTS, 'main')
    if '--out' in args:
        i = args.index('--out')
        folder = args[i + 1]
        del args[i:i + 2]
    os.makedirs(folder, exist_ok=True)
    blocks = [(args[1], float(args[2]))] if len(args) == 3 else \
             [(load, s.MAIN_Q) for load in s.COURIER_INTERVALS]
    for load, q in blocks:
        run_block(load, q, int(args[0]), folder)
