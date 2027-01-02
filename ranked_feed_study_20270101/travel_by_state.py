"""
Why are travel savings smaller at high load? Splits travel into the pickup drive (assignment to
pickup) and the part after pickup, and by whether a courier was idle when the customer arrived.
Customer-first against choice-aware at theta 0.25, 24 replications (exploratory, after the main study).

Run: python ranked_feed_study_20270101/travel_by_state.py
"""
import os
from multiprocessing import Pool

import numpy as np

import main_analysis
import metrics
import settings as s

THETA, REPLICATIONS = 0.25, 24
FEEDS = ('customer_first', 'choice_aware')


def run(task):
    load, mode, r = task
    config = s.make_config(mode, s.MAIN_Q, s.COURIER_INTERVALS[load], THETA)
    orders = [o for o in metrics.run_replication(config, r, 4000)['repositories']['order'].find_all()
              if o.arrival_time >= 1000 and o.delivery_time is not None]
    groups = {'all': orders, 'courier idle': [o for o in orders if o.arrival_state == 'immediate'],
              'no courier idle': [o for o in orders if o.arrival_state == 'queued']}
    return task, {g: (np.mean([o.pickup_time - o.assignment_time for o in x]),
                      np.mean([o.delivery_time - o.pickup_time for o in x]), len(x) / len(orders))
                  for g, x in groups.items()}


if __name__ == '__main__':
    with Pool(4) as pool:
        out = dict(pool.map(run, [(l, m, r) for l in s.COURIER_INTERVALS for m in FEEDS
                                  for r in range(REPLICATIONS)], chunksize=1))
    lines = [f'Choice-aware (theta {THETA}) minus customer-first, minutes, {REPLICATIONS} replications',
             f'{"load":5s} {"customers who arrived with":27s} {"share (CF)":>10s} {"pickup drive":>16s} {"after pickup":>16s}']
    for load in s.COURIER_INTERVALS:
        for group in ('all', 'courier idle', 'no courier idle'):
            a, b = [np.array([out[(load, m, r)][group] for r in range(REPLICATIONS)]) for m in FEEDS]
            lines.append(f'{load:5s} {group:27s} {100 * a[:, 2].mean():9.0f}% '
                         + ' '.join(main_analysis.cell(b[:, i] - a[:, i]) for i in (0, 1)))
    print('\n'.join(lines))
    with open(os.path.join(s.RESULTS, 'travel_by_state.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
