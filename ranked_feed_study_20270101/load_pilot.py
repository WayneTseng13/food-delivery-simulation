"""
Load pilot: which courier intervals give low and high load under the new feed?
Customer-first feed, both attention curves, 4000 minutes with 1000 minutes of warm-up.

Run: python ranked_feed_study_20270101/load_pilot.py <replications> <interval> [<interval> ...]
"""
import os
import sys
from multiprocessing import Pool

import numpy as np

import metrics
import settings as s
from delivery_sim.utils.ranked_feed_policy import expected_pickup_distance

DURATION, WARMUP = 4000, 1000
SHOWN = ['conversion', 'utilisation', 'idle_seen', 'wait', 'fulfilment', 'bundled', 'backlog',
         'backlog_end', 'delivered', 'couriers']


def run(task):
    q, interval, replication = task
    result = metrics.run_replication(s.make_config('customer_first', q, interval), replication, DURATION)
    return task, metrics.summarise(result, WARMUP), metrics.solo_pickups(result, WARMUP)


if __name__ == '__main__':
    replications, intervals = int(sys.argv[1]), [float(x) for x in sys.argv[2:]]
    tasks = [(q, i, r) for i in sorted(intervals, reverse=True) for q in s.U0 for r in range(replications)]
    with Pool(4) as pool:
        out = pool.map(run, tasks, chunksize=1)
    restaurants = s.build_infrastructure().get_restaurant_repository().find_all()
    expected = {r.restaurant_id: expected_pickup_distance(r.location, s.AREA) for r in restaurants}

    lines = [f"Customer-first feed, {replications} replications of {DURATION} min, warm-up {WARMUP} min",
             "slope = change in waiting orders per 1000 min, mean +/- standard error over replications",
             "pickup = real solo pickup km when no courier was idle; match = correlation with the estimate", "",
             f"{'q':>5s} {'min':>5s} " + ' '.join(f'{k[:11]:>11s}' for k in SHOWN)
             + f" {'slope':>15s} {'pickup':>7s} {'match':>6s}"]
    for q in s.U0:
        for i in sorted(intervals):
            rows = [m for (a, b, _), m, _ in out if (a, b) == (q, i)]
            slope = 1000 * np.array([m['backlog_slope'] for m in rows])
            solo = [x for (a, b, _), _, p in out if (a, b) == (q, i) for x in p]
            real = [np.mean([km for rid, km in solo if rid == r]) if any(rid == r for rid, _ in solo)
                    else np.nan for r in expected]
            ok = ~np.isnan(real)
            match = np.corrcoef(np.array(real)[ok], np.array(list(expected.values()))[ok])[0, 1]
            lines.append(f"{q:5.2f} {i:5.1f} "
                         + ' '.join(f"{np.mean([m[k] for m in rows]):11.3f}" for k in SHOWN)
                         + f" {slope.mean():+7.2f} +/-{slope.std(ddof=1) / len(slope) ** .5:5.2f}"
                         + f" {np.mean([km for _, km in solo]):7.2f} {match:6.2f}")
    print("\n".join(lines))
    with open(os.path.join(s.RESULTS, 'load_pilot.txt'), 'w') as f:
        f.write("\n".join(lines) + "\n")
