"""
Display-control study: simulation runs.

Design
  Loads      driver every 7 min (LOW: an idle driver is available ~60% of the time)
             and every 10 min (HIGH: a queue exists ~80% of the time, still stable);
             one customer per minute. Chosen from display_load_probe.py.
  Customers  U = -beta*d - gamma*price + ln w + Gumbel, and a no-order option u0
             (90% order when everything is shown). Hidden restaurants: w = epsilon = 0.1.
  Displays   full         every restaurant shown (reference)
             radius(r)    restaurants within r km (at least the nearest)
             value(rho)   value-ordered set maximizing E[price - rho * fleet km]
  Paired     all cells share the operational master seed: replication i of every
             cell sees the same arrival times, customer locations and choice draws.

Run:  python display_study.py [reps]   -> results/display_study_r{reps}.pkl
"""
import sys
import time
import pickle
from multiprocessing import Pool

import numpy as np

from display_common import (make_config, run_cell, load_calibration, CONVERSION_TARGET, EPSILON,
                            RESULTS, DURATION, WARMUP)

LOADS = {'low': 7.0, 'high': 10.0}
RADII = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0]
RHOS = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0]


def build_cells(u0, eps=EPSILON, radii=RADII, rhos=RHOS, loads=LOADS):
    cells = []
    for load, ratio in loads.items():
        cells.append(((load, 'full', None), make_config(ratio, u0)))
        for r in radii:
            cells.append(((load, 'radius', r), make_config(ratio, u0, 'radius', eps=eps, radius=r)))
        for rho in rhos:
            cells.append(((load, 'value', rho), make_config(ratio, u0, 'value', eps=eps, rho=rho)))
    return cells


if __name__ == '__main__':
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    u0 = load_calibration()['u0'][str(CONVERSION_TARGET)]
    cells = build_cells(u0)
    print(f"{len(cells)} cells x {reps} reps, u0={u0:.3f}, eps={EPSILON}", flush=True)
    t0 = time.time()
    with Pool(4) as pool:
        results = dict(pool.starmap(run_cell, [(k, c, reps, u0) for k, c in cells], chunksize=1))
    print(f"done in {time.time() - t0:.0f}s", flush=True)
    meta = dict(reps=reps, duration=DURATION, warmup=WARMUP, u0=u0, eps=EPSILON, loads=LOADS,
                radii=RADII, rhos=RHOS)
    with open(f'{RESULTS}/display_study_r{reps}.pkl', 'wb') as f:
        pickle.dump({'meta': meta, 'results': results}, f)
