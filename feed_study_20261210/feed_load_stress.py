"""
Load stress test: does feed ordering help when the system is near or past its tipping point?

Step 1 (probe):  python feed_load_stress.py probe 3 11 12 13 14
    few reps of random / customer_first at several ratios; prints stability diagnostics.
Step 2 (study):  python feed_load_stress.py study 20 <ratio> [<ratio> ...]
    key feed policies at the chosen ratio(s) -> results/load_stress_r{reps}.pkl

Stability diagnostics (post-warmup arrival cohort):
    backlog_slope    unassigned orders, linear trend per minute
    backlog_end      unassigned orders at the end of the run
    undelivered      share of cohort orders not delivered by the end
    assign_w1..w3    mean assignment wait of orders arriving in [500,1000), [1000,1500), [1500,2000)
                     (assigned orders only -> survivors; read together with undelivered)
"""
import os
import sys
import time
import pickle
from multiprocessing import Pool

import numpy as np

import feed_study as fs
from feed_common import HERE

# run length can be overridden for the stress test (initial backlog drains slowly at high load)
DURATION = float(os.environ.get('STRESS_DURATION', 2000))
WARMUP = float(os.environ.get('STRESS_WARMUP', 500))
fs.WARMUP = WARMUP
_third = (DURATION - WARMUP) / 3
WINDOWS = [(WARMUP + i * _third, WARMUP + (i + 1) * _third) for i in range(3)]

POLICIES = [('none', None), ('random', None), ('customer_first', None),
            ('greedy', 0.0), ('aware', 0.0), ('aware', 0.15), ('greedy', 1000.0), ('aware', 1000.0)]


def summarize_ext(rep):
    out = fs.summarize(rep)
    orders = rep['repositories']['order'].find_all()
    end = rep['run_context']['simulation_duration']
    cohort = [o for o in orders if o.arrival_time >= WARMUP]
    out['backlog_end'] = sum(1 for o in orders if o.assignment_time is None)
    out['undelivered'] = np.mean([o.delivery_time is None for o in cohort])
    for i, (a, b) in enumerate(WINDOWS, 1):
        win = [o for o in cohort if a <= o.arrival_time < b]
        asg = [o.assignment_time - o.arrival_time for o in win if o.assignment_time is not None]
        out[f'assign_w{i}'] = np.mean(asg) if asg else np.nan
        out[f'unassigned_w{i}'] = np.mean([o.assignment_time is None for o in win])
    out['delivered_per_min'] = sum(1 for o in cohort if o.delivery_time is not None) / (end - WARMUP)
    return out


def run_cell(key, cfg, reps):
    fs.quiet_logging()
    t0 = time.time()
    from delivery_sim.simulation.simulation_runner import SimulationRunner
    from delivery_sim.simulation.configuration import ExperimentConfig, ScoringConfig
    runner = SimulationRunner(fs.get_infrastructure())
    exp = ExperimentConfig(simulation_duration=DURATION, num_replications=reps,
                           operational_master_seed=fs.MASTER_SEED, collection_interval=1.0)
    results = runner.run_experiment(operational_config=cfg, experiment_config=exp,
                                    scoring_config=ScoringConfig())
    return key, [summarize_ext(r) for r in results], time.time() - t0


def _star(a):
    return run_cell(*a)


def show(key, s):
    m = lambda k: np.nanmean([x[k] for x in s])
    print(f"  {str(key):32s} slope {m('backlog_slope'):+.4f}  backlog_end {m('backlog_end'):6.1f}  "
          f"undeliv {m('undelivered'):.3f}  assign w1/w2/w3 {m('assign_w1'):6.1f}/{m('assign_w2'):6.1f}/"
          f"{m('assign_w3'):6.1f}  unasg w3 {m('unassigned_w3'):.3f}  fulfil {m('fulfil'):6.1f}  util {m('utilization'):.3f}  "
          f"leg {m('leg_km'):.3f}  price {m('revenue'):.2f}", flush=True)


if __name__ == '__main__':
    print(f"duration {DURATION:g}, warmup {WARMUP:g}, windows {[(round(a), round(b)) for a, b in WINDOWS]}")
    mode, reps, ratios = sys.argv[1], int(sys.argv[2]), [float(x) for x in sys.argv[3:]]
    if mode == 'probe':
        pols = [('random', None), ('customer_first', None)]
    elif mode == 'anchor':
        pols = [('none', None), ('customer_first', None)]
    else:
        pols = POLICIES
    cells = []
    for r in ratios:
        for feed, lam in pols:
            cfg = fs.make_config(r, None if feed == 'none' else feed, lam or 0.0)
            cells.append(((r, feed, lam), cfg))
    t0 = time.time()
    res = {}
    with Pool(2) as pool:
        for key, s, dt in pool.imap_unordered(_star, [(k, c, reps) for k, c in cells]):
            res[key] = s
            print(f"[{dt:.0f}s]", end='')
            show(key, s)
    tag = f"{mode}_r{reps}_d{DURATION:g}_" + "_".join(f"{r:g}" for r in ratios)
    pickle.dump(res, open(os.path.join(HERE, 'results', f'load_stress_{tag}.pkl'), 'wb'))
    print(f"done in {time.time() - t0:.0f}s")
