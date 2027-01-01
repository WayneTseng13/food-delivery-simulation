"""
Two checks at high load, before the main runs.

stability     Long runs (12,000 min): does the number of waiting orders keep growing under
              any policy? Mean backlog per 1000 minutes, which also shows the warm-up.
replications  How much do policy differences vary between replications (same customers and
              couriers in both)? Only the spread is printed, not the differences themselves,
              so that the design is fixed before any result is seen.

Run: python ranked_feed_study_20270101/stability_check.py stability|replications
"""
import os
import sys
from multiprocessing import Pool

import numpy as np

import metrics
import settings as s

LONG, BLOCK = 12000, 1000
POLICIES = [('random', 0.0), ('customer_first', 0.0), ('greedy', 1.0), ('choice_aware', 1.0)]
COMPARED = [('choice_aware', 0.0), ('choice_aware', 1.0), ('greedy', 1.0)]
OUTCOMES = ['conversion', 'revenue', 'fulfilment', 'distance', 'utilisation']


def backlog_by_block(task):
    mode, theta, q, replication = task
    result = metrics.run_replication(s.make_config(mode, q, s.COURIER_INTERVALS['high'], theta),
                                     replication, LONG)
    orders = result['repositories']['order'].find_all()
    grid = np.arange(0, LONG, 1.0)
    arrived = np.sort([o.arrival_time for o in orders])
    assigned = np.sort([o.assignment_time for o in orders if o.assignment_time is not None])
    backlog = np.searchsorted(arrived, grid, 'right') - np.searchsorted(assigned, grid, 'right')
    return (mode, theta, q), backlog.reshape(-1, BLOCK).mean(1)


def one(task):
    mode, theta, q, load, replication = task
    result = metrics.run_replication(s.make_config(mode, q, s.COURIER_INTERVALS[load], theta),
                                     replication, 4000)
    return task, metrics.summarise(result, 1000)


if __name__ == '__main__':
    which, lines = sys.argv[1], []
    with Pool(4) as pool:
        if which == 'stability':
            tasks = [(m, t, q, r) for m, t in POLICIES for q in s.U0 for r in range(4)]
            out = pool.map(backlog_by_block, tasks, chunksize=1)
            lines.append(f"Waiting orders per {BLOCK}-min block, high load "
                         f"({s.COURIER_INTERVALS['high']} min per courier), mean of 4 replications")
            for m, t in POLICIES:
                for q in s.U0:
                    blocks = np.mean([b for key, b in out if key == (m, t, q)], axis=0)
                    lines.append(f"{m:15s} theta {t:.0f} q {q:4.2f} " + ' '.join(f'{x:6.1f}' for x in blocks))
        else:
            n = 8
            policies = [('customer_first', 0.0)] + COMPARED
            tasks = [(m, t, 0.75, load, r) for load in s.COURIER_INTERVALS for m, t in policies for r in range(n)]
            out = dict(pool.map(one, tasks, chunksize=1))
            lines.append("95% margin of error of the difference to customer-first, q = 0.75 "
                         f"(spread estimated from {n} replications)")
            lines.append(f"{'load':>5s} {'policy':>15s} {'theta':>5s} {'reps':>5s} "
                         + ' '.join(f'{k:>11s}' for k in OUTCOMES))
            for load in s.COURIER_INTERVALS:
                for m, t in COMPARED:
                    for reps in (20, 50):
                        margin = [1.96 * np.std([out[(m, t, 0.75, load, r)][k]
                                                 - out[('customer_first', 0.0, 0.75, load, r)][k]
                                                 for r in range(n)], ddof=1) / reps ** 0.5 for k in OUTCOMES]
                        lines.append(f"{load:>5s} {m:>15s} {t:5.2f} {reps:5d} "
                                     + ' '.join(f'{x:11.4f}' for x in margin))
    print("\n".join(lines))
    with open(os.path.join(s.RESULTS, f'check_{which}.txt'), 'w') as f:
        f.write("\n".join(lines) + "\n")
