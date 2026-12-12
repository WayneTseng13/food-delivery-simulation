"""
Preliminary runs: which driver inter-arrival times represent LOW and HIGH load?

Reference display: every restaurant shown (no hiding, no ordering), outside option
on at the central walk-away level (90% order). A few replications per ratio,
long runs (4000 min, 1000 warm-up) so slow backlog growth is visible.

    python display_load_probe.py 3 6 8 10 12 14 16   -> results/load_probe.pkl
"""
import sys
import time
import pickle
from multiprocessing import Pool

import numpy as np

from display_common import make_config, run_cell, load_calibration, CONVERSION_TARGET, RESULTS, DURATION, WARMUP

if __name__ == '__main__':
    reps = int(sys.argv[1])
    ratios = [float(x) for x in sys.argv[2:]]
    u0 = load_calibration()['u0'][str(CONVERSION_TARGET)]
    t0 = time.time()
    with Pool(4) as pool:
        out = dict(pool.starmap(run_cell, [((r,), make_config(r, u0), reps, u0) for r in ratios]))
    print(f"duration {DURATION}, warm-up {WARMUP}, {reps} reps, {time.time() - t0:.0f}s")
    keys = ['conversion', 'utilization', 'idle_share_time', 'imm_rate', 'assign_wait', 'fulfil',
            'backlog', 'backlog_slope', 'backlog_end', 'delivered', 'active_drivers', 'delivered_per_min']
    print('ratio ' + ' '.join(f'{k[:10]:>10s}' for k in keys))
    for (r,), s in sorted(out.items()):
        print(f'{r:5.1f} ' + ' '.join(f'{np.mean([x[k] for x in s]):10.3f}' for k in keys))
    print('reps with growing backlog (slope > 0.005/min):',
          {r: sum(x['backlog_slope'] > 0.005 for x in s) for (r,), s in sorted(out.items())})
    with open(f'{RESULTS}/load_probe.pkl', 'wb') as f:
        pickle.dump(out, f)
