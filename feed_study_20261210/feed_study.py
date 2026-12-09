"""
Minimal feed-curation study: simulation runs.

Design
  Loads      mean driver inter-arrival 7 min (lighter) and 10 min (heavier); orders every 1 min
  Customers  one kind: U = -beta*d - gamma*price + ln w(position) + Gumbel  (beta, gamma from calibration)
  Feed       candidates = customer's 4 most likely restaurants; positions weighted 2, 1.5, 1.25, 1.125
  Policies   none            no display effects (all weights 1): link to the earlier model's U
             random          random order of the candidates (neutral reference)
             customer_first  candidates by the customer's own probability
             greedy(lam)     candidates by v = lam*price - fleet km
             aware(lam)      exact best order for expected v (all 24 orders checked)
             lam in LAMBDAS (km per $); lam = 1000 stands for "pure commercial"
  Paired     all cells share the operational master seed: replication i of every cell sees
             the same order arrival times, customer locations and selection-stream draws.

Run:  python feed_study.py [reps]      -> results/feed_study_results.pkl
"""
import os
import sys
import time
import pickle
from multiprocessing import Pool

import numpy as np

from feed_common import (HERE, AREA, NUM_RESTAURANTS, DRIVER_SPEED, STRUCTURAL_SEED, PRICE_LOW,
                         PRICE_HIGH, PRICE_SEED, GAMMA, POSITION_WEIGHTS, RATIOS, DURATION,
                         WARMUP, MASTER_SEED, PAIRING, SERVICE, load_calibration)
from delivery_sim.simulation.configuration import (StructuralConfig, OperationalConfig,
                                                   ExperimentConfig, LoggingConfig, ScoringConfig)
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

LAMBDAS = [0.0, 0.05, 0.15, 0.5, 1000.0]
CAL = load_calibration()
BETA = CAL['beta']

_INFRA = None


def quiet_logging():
    configure_logging(LoggingConfig(console_level="ERROR", component_levels={
        "services": "ERROR", "entities": "ERROR", "repositories": "ERROR",
        "utils": "ERROR", "system_data": "ERROR", "simulation.runner": "ERROR",
        "infrastructure": "ERROR", "experimental.runner": "ERROR"}))


def get_infrastructure():
    global _INFRA
    if _INFRA is None:
        infra = Infrastructure(StructuralConfig(AREA, NUM_RESTAURANTS, DRIVER_SPEED), STRUCTURAL_SEED)
        assign_evenly_spaced_prices(infra.get_restaurant_repository(), PRICE_LOW, PRICE_HIGH, PRICE_SEED)
        InfrastructureAnalyzer(infra).analyze_complete_infrastructure()
        _INFRA = infra
    return _INFRA


def make_config(ratio, feed, lam=0.0):
    return OperationalConfig(mean_order_inter_arrival_time=1.0,
                             mean_driver_inter_arrival_time=ratio, **PAIRING, **SERVICE,
                             curation_policy=None, customer_distance_sensitivity=BETA,
                             recommendation_boost=0.0, customer_price_sensitivity=GAMMA,
                             feed_policy=feed, feed_lambda=lam,
                             feed_position_weights=POSITION_WEIGHTS)


def build_cells():
    cells = []
    for ratio in RATIOS:
        cells.append(((ratio, 'none', None), make_config(ratio, None)))
        cells.append(((ratio, 'random', None), make_config(ratio, 'random')))
        cells.append(((ratio, 'customer_first', None), make_config(ratio, 'customer_first')))
        for lam in LAMBDAS:
            cells.append(((ratio, 'greedy', lam), make_config(ratio, 'greedy', lam)))
            cells.append(((ratio, 'aware', lam), make_config(ratio, 'aware', lam)))
    return cells


def summarize(rep):
    """Per-replication summary over the post-warmup arrival cohort."""
    orders = rep['repositories']['order'].find_all()
    end = rep['run_context']['simulation_duration']
    rest = get_infrastructure().get_restaurant_repository().find_all()
    cohort = [o for o in orders if o.arrival_time >= WARMUP]
    done = [o for o in cohort if o.delivery_time is not None]
    assigned = [o for o in cohort if o.assignment_time is not None]
    out = {'n': len(cohort)}
    out['fulfil'] = np.mean([o.delivery_time - o.arrival_time for o in done])
    out['assign'] = np.mean([o.assignment_time - o.arrival_time for o in assigned])
    out['pickup'] = np.mean([o.pickup_time - o.assignment_time for o in done])
    out['deliver'] = np.mean([o.delivery_time - o.pickup_time for o in done])
    out['delivered'] = len(done) / len(cohort)
    legs = np.array([calculate_distance(o.restaurant_location, o.customer_location) for o in cohort])
    prices = np.array([o.restaurant_price for o in cohort])
    out['leg_km'] = legs.mean()
    out['revenue'] = prices.mean()                      # average price per order (commission folded)
    # customer's own deterministic utility of the chosen restaurant (no display term), in km-equivalents
    out['cust_util_km'] = np.mean(-legs - (GAMMA / BETA) * prices)
    nearest = []
    for o in cohort:
        d = [calculate_distance(r.location, o.customer_location) for r in rest]
        nearest.append(calculate_distance(o.restaurant_location, o.customer_location) <= min(d) + 1e-12)
    out['p_nearest'] = np.mean(nearest)
    out['imm_rate'] = np.mean([o.arrival_state == 'immediate' for o in cohort])
    a = np.array([o.arrival_time for o in cohort])
    s = np.array([o.assignment_time if o.assignment_time is not None else np.inf for o in cohort])
    grid = np.arange(WARMUP, end, 1.0)
    unassigned = np.array([np.sum((a <= t) & (s > t)) for t in grid])
    out['backlog'] = unassigned.mean()
    out['backlog_slope'] = np.polyfit(grid, unassigned, 1)[0]
    snaps = [x for x in rep['system_snapshots'] if x['timestamp'] >= WARMUP]
    out['utilization'] = np.mean([x['driver_utilization'] for x in snaps])
    out['active_drivers'] = np.mean([x['active_drivers'] for x in snaps])
    fd = [o.feed_decision for o in cohort if o.feed_decision is not None]
    if fd:
        pos = [d['chosen_position'] for d in fd]
        for m in (1, 2, 3, 4):
            out[f'pos{m}'] = np.mean([p == m for p in pos])
        out['pos_none'] = np.mean([p is None for p in pos])
        out['top_agree'] = np.mean([d['top_agrees_with_greedy'] for d in fd])
        out['rank_agree'] = np.mean([d['ranking_agrees_with_greedy'] for d in fd])
        out['nearest_on_top'] = np.mean([d['ranking'][0] == d['nearest_id'] for d in fd])
    # per-restaurant demand shares
    ids = [r.restaurant_id for r in rest]
    loc_to_id = {tuple(r.location): r.restaurant_id for r in rest}
    origin = [loc_to_id[tuple(o.restaurant_location)] for o in cohort]
    out['shares'] = {i: origin.count(i) / len(origin) for i in ids}
    return out


def run_cell(key, cfg, reps):
    quiet_logging()
    t0 = time.time()
    runner = SimulationRunner(get_infrastructure())
    exp = ExperimentConfig(simulation_duration=DURATION, num_replications=reps,
                           operational_master_seed=MASTER_SEED, collection_interval=1.0)
    results = runner.run_experiment(operational_config=cfg, experiment_config=exp,
                                    scoring_config=ScoringConfig())
    summaries = [summarize(r) for r in results]
    return key, summaries, time.time() - t0


if __name__ == '__main__':
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    cells = build_cells()
    print(f"{len(cells)} cells x {reps} reps, beta={BETA:.4f}, gamma={GAMMA}", flush=True)
    t0 = time.time()
    results = {}
    with Pool(2) as pool:
        for key, summaries, dt in pool.starmap(run_cell, [(k, c, reps) for k, c in cells], chunksize=1):
            results[key] = summaries
            print(f"  {key} done in {dt:.0f}s  fulfil={np.mean([s['fulfil'] for s in summaries]):.2f}", flush=True)
    os.makedirs(os.path.join(HERE, 'results'), exist_ok=True)
    meta = dict(reps=reps, duration=DURATION, warmup=WARMUP, beta=BETA, gamma=GAMMA,
                lambdas=LAMBDAS, position_weights=POSITION_WEIGHTS, ratios=RATIOS,
                price_seed=PRICE_SEED, prices=CAL['prices'])
    with open(os.path.join(HERE, 'results', f'feed_study_results_r{reps}.pkl'), 'wb') as f:
        pickle.dump({'results': results, 'meta': meta}, f)
    print(f"done in {time.time() - t0:.0f}s", flush=True)
