"""
Sensitivity check (small): do the main comparisons survive other behaviour levels?

High load only, 10 paired replications, a reduced grid:
    A. epsilon = 0.3   (hidden restaurants found more easily), 90% conversion
    B. epsilon = 0.1,  80% conversion (customers more willing to leave)
    C. epsilon = 0.0   (hidden means gone),                   90% conversion

    python display_sensitivity.py   -> results/display_sensitivity.txt
"""
import pickle
from multiprocessing import Pool

import numpy as np

from display_common import make_config, run_cell, load_calibration, RESULTS
from display_study import build_cells

SCEN = {'A_eps0.3': (0.3, '0.9'), 'B_conv0.8': (0.1, '0.8'), 'C_eps0.0': (0.0, '0.9')}
RADII = [1.5, 2.5, 4.0]
RHOS = [0.0, 2.0, 4.0, 8.0]

if __name__ == '__main__':
    cal = load_calibration()
    jobs = []
    for name, (eps, conv) in SCEN.items():
        u0 = cal['u0'][conv]
        for key, cfg in build_cells(u0, eps=eps, radii=RADII, rhos=RHOS, loads={'high': 10.0}):
            jobs.append(((name,) + key, cfg, 10, u0))
    with Pool(4) as pool:
        res = dict(pool.starmap(run_cell, jobs, chunksize=1))
    lines = []
    for name in SCEN:
        lines.append(f"\n== {name} (high load, 10 reps)")
        lines.append(f"{'display':12s} {'conv':>6s} {'$/arr':>6s} {'fulfil':>6s} {'cust_u':>6s}")
        for key in sorted(k for k in res if k[0] == name):
            s = res[key]
            nm = 'full' if key[2] == 'full' else f"{key[2]}({key[3]})"
            lines.append(f"{nm:12s} " + ' '.join(f"{np.mean([x[k] for x in s]):6.2f}" if k != 'conversion'
                                                 else f"{np.mean([x[k] for x in s]):6.3f}"
                                                 for k in ('conversion', 'revenue_per_arrival', 'fulfil', 'cust_util_km')))
    txt = '\n'.join(lines)
    print(txt)
    open(f'{RESULTS}/display_sensitivity.txt', 'w').write(txt + '\n')
    pickle.dump(res, open(f'{RESULTS}/display_sensitivity.pkl', 'wb'))
