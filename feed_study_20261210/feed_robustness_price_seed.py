"""
Robustness check: a different assignment of prices to restaurants (price seed 2 instead of 1).

beta is recalibrated to the same 40% label under the new prices; everything else is unchanged.
Key cells only (both loads): random, customer_first, greedy/aware at lambda in {0, 0.15, inf}.

Run:  python feed_robustness_price_seed.py [reps]  -> results/robustness_price_seed2_r{reps}.txt
"""
import os
import sys
import pickle
import numpy as np
from multiprocessing import Pool
from scipy import stats

import feed_calibration as fc
import feed_study as fs
from feed_common import HERE, P_NEAREST_TARGET, RATIOS

NEW_SEED = 2
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 50

# recalibrate beta for the new price assignment
fc.PRICE_SEED = NEW_SEED
ids, R, p, C, D = fc.setup()
beta = fc.calibrate_beta(D, p, P_NEAREST_TARGET)
near = D.argmin(1)
catch = np.bincount(near, minlength=len(ids)) / len(C)

# point the study module at the new world (inherited by forked workers)
fs.PRICE_SEED = NEW_SEED
fs.BETA = beta
fs._INFRA = None

CELLS = []
for ratio in RATIOS:
    CELLS.append(((ratio, 'random', None), fs.make_config(ratio, 'random')))
    CELLS.append(((ratio, 'customer_first', None), fs.make_config(ratio, 'customer_first')))
    for lam in (0.0, 0.15, 1000.0):
        CELLS.append(((ratio, 'greedy', lam), fs.make_config(ratio, 'greedy', lam)))
        CELLS.append(((ratio, 'aware', lam), fs.make_config(ratio, 'aware', lam)))


def ci(x):
    return x.mean(), stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


if __name__ == '__main__':
    with Pool(2) as pool:
        out = pool.starmap(fs.run_cell, [(k, c, REPS) for k, c in CELLS], chunksize=1)
    res = {k: s for k, s, _ in out}
    pickle.dump(res, open(os.path.join(HERE, 'results', f'robustness_price_seed2_r{REPS}.pkl'), 'wb'))
    arr = lambda k, m: np.array([s[m] for s in res[k]])
    L = [f"ROBUSTNESS: price seed {NEW_SEED}, beta recalibrated = {beta:.4f}, {REPS} paired reps",
         "prices: " + " ".join(f"{i}:${x:.2f}" for i, x in zip(ids, p)),
         f"corr(price, catchment) = {np.corrcoef(p, catch)[0, 1]:+.2f}"]
    for ratio in RATIOS:
        kr = (ratio, 'customer_first', None)
        L.append(f"ratio {ratio:g}: paired vs customer_first (Δfulfil min, Δprice $)")
        for k in [(ratio, 'random', None)] + [(ratio, pp, l) for l in (0.0, 0.15, 1000.0) for pp in ('greedy', 'aware')]:
            mf, hf = ci(arr(k, 'fulfil') - arr(kr, 'fulfil'))
            mr, hr = ci(arr(k, 'revenue') - arr(kr, 'revenue'))
            L.append(f"   {k[1]:14} λ={k[2]}: Δfulfil {mf:+.2f}±{hf:.2f}  Δprice {mr:+.2f}±{hr:.2f}")
        for l in (0.0, 0.15, 1000.0):
            ka, kg = (ratio, 'aware', l), (ratio, 'greedy', l)
            mf, hf = ci(arr(ka, 'fulfil') - arr(kg, 'fulfil'))
            mr, hr = ci(arr(ka, 'revenue') - arr(kg, 'revenue'))
            L.append(f"   aware - greedy λ={l}: Δfulfil {mf:+.2f}±{hf:.2f}  Δprice {mr:+.2f}±{hr:.2f}")
    text = "\n".join(L)
    print(text)
    open(os.path.join(HERE, 'results', f'robustness_price_seed2_r{REPS}.txt'), 'w').write(text + "\n")
