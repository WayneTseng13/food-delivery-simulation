"""
Price-sensitivity sweep: how does the strength of price in customers' choice change what feed
ordering can do?

Levels: share of customers choosing a $10-cheaper restaurant at equal distance
    50% (price ignored), 73% (main study), 85%, 95%.
For each level gamma = ln(s / (1 - s)) / 10 and beta is recalibrated so that 40% of customers
still order from their nearest restaurant with no display effects (the behavioural anchor held
fixed across levels). Everything else is unchanged.

Step 1 (offline, choice level): python feed_price_sweep.py offline
Step 2 (simulation):            python feed_price_sweep.py sim 20
    the 73% level is not re-run: replications 1..20 of the main study are the identical runs.
"""
import os
import sys
import math
import time
import pickle
import itertools
from multiprocessing import Pool

import numpy as np

import feed_calibration as fc
import feed_study as fs
from feed_common import HERE, P_NEAREST_TARGET, RATIOS, POSITION_WEIGHTS

SHARES = [0.50, 0.73, 0.85, 0.95]
POLICIES = [('none', None), ('random', None), ('customer_first', None),
            ('greedy', 0.0), ('aware', 0.0), ('aware', 0.15), ('greedy', 1000.0), ('aware', 1000.0)]


def gamma_of(share):
    return round(math.log(share / (1 - share)) / 10.0, 4)


def calibrate(share):
    fc.GAMMA = gamma_of(share)
    ids, R, p, C, D = fc.setup()
    return fc.GAMMA, fc.calibrate_beta(D, p, P_NEAREST_TARGET), (ids, R, p, C, D)


def offline():
    w = np.array(POSITION_WEIGHTS)
    perms = list(itertools.permutations(range(4)))
    for share in SHARES:
        g, b, (ids, R, p, C, D) = calibrate(share)
        S = len(D)
        idx = np.arange(S)
        U = -b * D - g * p[None, :]
        E = np.exp(U - U.max(1, keepdims=True))
        P = E / E.sum(1, keepdims=True)
        near = D.argmin(1)
        cand = np.argsort(-P, 1, kind='stable')[:, :4]

        def outcome(order):
            W = np.ones_like(D)
            for k in range(4):
                W[idx, order[:, k]] = w[k]
            X = E * W
            Q = X / X.sum(1, keepdims=True)
            return (Q * D).sum(1).mean(), (Q @ p).mean()

        def sort_cand(key):
            sc = np.take_along_axis(key, cand, 1)
            return np.take_along_axis(cand, np.argsort(-sc, 1, kind='stable'), 1)

        rnd = np.mean([outcome(cand[:, list(pm)]) for pm in perms], 0)
        cf = outcome(cand)
        og = outcome(sort_cand(-D))
        cg = outcome(sort_cand(np.tile(p, (S, 1)).astype(float)))
        dd = np.take_along_axis(D, cand, 1)
        pp = p[cand]
        print(f"share {share:.2f}: gamma {g:.4f} beta {b:.4f}  $10 = {10 * g / b:.2f} km | "
              f"favourite not nearest {np.mean(P.argmax(1) != near):.3f} | "
              f"within-top4 utility spread dist {np.mean(b * dd.std(1)):.2f} price {np.mean(g * pp.std(1)):.2f} | "
              f"corr(p,d) in top4 {np.corrcoef(pp.ravel() - pp.mean(1).repeat(4), dd.ravel() - dd.mean(1).repeat(4))[0, 1]:+.2f}")
        print(f"     leg km / price: none {(P * D).sum(1).mean():.3f}/{(P @ p).mean():.2f}  random {rnd[0]:.3f}/{rnd[1]:.2f}  "
              f"cust-first {cf[0]:.3f}/{cf[1]:.2f}  nearest-first {og[0]:.3f}/{og[1]:.2f}  price-first {cg[0]:.3f}/{cg[1]:.2f}"
              f"  | O gain beyond cust-first {cf[0] - og[0]:.3f} km; commercial km cost vs cust-first {cg[0] - cf[0]:+.3f}, "
              f"revenue {cg[1] - cf[1]:+.2f}")


def _star(a):
    return fs.run_cell(*a)


def sim(reps):
    cells = []
    meta = {}
    for share in SHARES:
        if share == 0.73:
            continue
        g, b, _ = calibrate(share)
        meta[share] = dict(gamma=g, beta=b)
        fs.GAMMA, fs.BETA = g, b          # make_config reads these at call time
        for ratio in RATIOS:
            for feed, lam in POLICIES:
                cfg = fs.make_config(ratio, None if feed == 'none' else feed, lam or 0.0)
                cells.append(((share, ratio, feed, lam), cfg))
    print(f"{len(cells)} cells x {reps} reps; levels {meta}", flush=True)
    t0 = time.time()
    res = {}
    with Pool(2) as pool:
        for key, s, dt in pool.imap_unordered(_star, [(k, c, reps) for k, c in cells]):
            res[key] = s
            print(f"  {key} {dt:.0f}s fulfil {np.mean([x['fulfil'] for x in s]):.2f} "
                  f"price {np.mean([x['revenue'] for x in s]):.2f} leg {np.mean([x['leg_km'] for x in s]):.3f}",
                  flush=True)
    # 73%: first `reps` replications of the main study (identical seeds and settings)
    main = pickle.load(open(os.path.join(HERE, 'results', 'feed_study_results_r100.pkl'), 'rb'))
    meta[0.73] = dict(gamma=main['meta']['gamma'], beta=main['meta']['beta'])
    for (ratio, feed, lam), s in main['results'].items():
        if (feed, lam) in POLICIES:
            res[(0.73, ratio, feed, lam)] = s[:reps]
    pickle.dump({'results': res, 'meta': meta, 'reps': reps},
                open(os.path.join(HERE, 'results', f'price_sweep_r{reps}.pkl'), 'wb'))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == '__main__':
    if sys.argv[1] == 'offline':
        offline()
    else:
        sim(int(sys.argv[2]))
