"""
Shared settings and helpers for the display-control study (Dec 2026).

Model (one customer kind, plus the option of not ordering):
    U_ij = -beta * d_ij - gamma * p_j + ln w_j + Gumbel        restaurant j
    U_i0 = u0 + Gumbel                                          not ordering
    w_j  = 1 if j is shown, epsilon if hidden (assortment);
           position weights for the ordered feed (comparison only)
Platform value of an order (value policy): v_ij = p_j - rho * c_ij, c = fleet km.

All parameter values live here. beta and gamma are the Dec 10 feed-study values
(40% order from their nearest restaurant; a $10-cheaper restaurant at equal
distance is chosen 73% of the time). u0 is filled in from display_calibration.py.
"""
import os
import sys
import json

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from delivery_sim.simulation.configuration import (StructuralConfig, OperationalConfig,
                                                   ExperimentConfig, LoggingConfig, ScoringConfig)
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

# Layout and prices (unchanged from all earlier studies)
AREA = 10.0
NUM_RESTAURANTS = 10
DRIVER_SPEED = 0.5
STRUCTURAL_SEED = 42
PRICE_LOW, PRICE_HIGH, PRICE_SEED = 10.0, 30.0, 1

# Customer behaviour (from the Dec 10 feed study calibration)
_FEED_CAL = os.path.join(PROJECT_ROOT, 'feed_study_20261210', 'results', 'calibration_results.json')
with open(_FEED_CAL) as _f:
    _fc = json.load(_f)
BETA = _fc['beta']            # 0.609 per km
GAMMA = _fc['gamma']          # 0.0995 per $
POSITION_WEIGHTS = tuple(_fc['position_weights'])

# Display-control behaviour (central values; reasons in display_calibration.py)
CONVERSION_TARGET = 0.90      # share who order when every restaurant is shown
EPSILON = 0.10                # odds multiplier of a hidden restaurant

# Simulation design
ORDER_INTERVAL = 1.0
MASTER_SEED = 42
PAIRING = dict(pairing_enabled=True, restaurants_proximity_threshold=4.0,
               customers_proximity_threshold=3.0)
SERVICE = dict(mean_service_duration=100, service_duration_std_dev=60,
               min_service_duration=30, max_service_duration=200)
DURATION = float(os.environ.get('DISPLAY_DURATION', 4000))
WARMUP = float(os.environ.get('DISPLAY_WARMUP', 1000))

CALIBRATION_FILE = os.path.join(HERE, 'results', 'display_calibration.json')
RESULTS = os.path.join(HERE, 'results')

_INFRA = None


def load_calibration():
    with open(CALIBRATION_FILE) as f:
        return json.load(f)


def quiet_logging():
    configure_logging(LoggingConfig(console_level="ERROR", component_levels={
        "services": "ERROR", "entities": "ERROR", "repositories": "ERROR",
        "utils": "ERROR", "system_data": "ERROR", "simulation.runner": "ERROR",
        "infrastructure": "ERROR", "experimental.runner": "ERROR"}))


def get_infrastructure():
    global _INFRA
    if _INFRA is None:
        quiet_logging()
        infra = Infrastructure(StructuralConfig(AREA, NUM_RESTAURANTS, DRIVER_SPEED), STRUCTURAL_SEED)
        assign_evenly_spaced_prices(infra.get_restaurant_repository(), PRICE_LOW, PRICE_HIGH, PRICE_SEED)
        InfrastructureAnalyzer(infra).analyze_complete_infrastructure()
        _INFRA = infra
    return _INFRA


def make_config(ratio, u0, display=None, eps=EPSILON, radius=None, rho=0.0, feed=None, feed_lam=0.0):
    """display: None (show everything) | 'radius' | 'value'; feed: an ordered-feed mode instead."""
    return OperationalConfig(mean_order_inter_arrival_time=ORDER_INTERVAL,
                             mean_driver_inter_arrival_time=ratio, **PAIRING, **SERVICE,
                             customer_distance_sensitivity=BETA, customer_price_sensitivity=GAMMA,
                             outside_option_utility=u0, assortment_policy=display,
                             hidden_visibility=eps, assortment_radius=radius,
                             assortment_fleet_price=rho, feed_policy=feed, feed_lambda=feed_lam,
                             feed_position_weights=POSITION_WEIGHTS)


def expected_welfare_km(customer_locations, shown_sets, rest_loc, rest_price, rest_ids, u0, eps):
    """
    Expected TRUE utility of each arriving customer, in km-equivalents, given what
    they were shown. The customer chooses with display-adjusted utilities
    V_j + ln w_j (+ Gumbel) but experiences V_j (+ Gumbel). For logit,
        E[experienced utility] = logsum(V + ln w, u0) - sum_j P_j ln w_j
    (constant dropped). Showing everything gives the usual logsum. Delivery time
    is NOT part of customer utility in this model.
    """
    Cl = np.asarray(customer_locations)
    Dm = np.linalg.norm(Cl[:, None, :] - rest_loc[None, :, :], axis=2)
    V = -BETA * Dm - GAMMA * rest_price[None, :]
    W = np.ones_like(V)
    for i, shown in enumerate(shown_sets):
        if shown is not None:
            W[i] = [1.0 if rid in shown else eps for rid in rest_ids]
    with np.errstate(divide='ignore'):
        lnW = np.log(W)
    Vt = V + lnW
    m = np.maximum(Vt.max(1), u0)
    S = np.exp(Vt - m[:, None]).sum(1) + np.exp(u0 - m)
    logsum = m + np.log(S)
    P = np.exp(Vt - logsum[:, None])
    corr = np.where(W > 0, P * np.where(W > 0, lnW, 0.0), 0.0).sum(1)
    return (logsum - corr) / BETA


def summarize(rep, u0, eps=EPSILON):
    """Per-replication summary over customers arriving after the warm-up."""
    orders = rep['repositories']['order'].find_all()
    lost = rep['lost_arrivals']
    end = rep['run_context']['simulation_duration']
    cohort = [o for o in orders if o.arrival_time >= WARMUP]
    lost_c = [l for l in lost if l['arrival_time'] >= WARMUP]
    done = [o for o in cohort if o.delivery_time is not None]
    arrivals = len(cohort) + len(lost_c)
    out = {'arrivals': arrivals, 'orders': len(cohort)}
    out['conversion'] = len(cohort) / arrivals
    prices = np.array([o.restaurant_price for o in cohort])
    legs = np.array([calculate_distance(o.restaurant_location, o.customer_location) for o in cohort])
    out['price_per_order'] = prices.mean()
    out['revenue_per_arrival'] = prices.sum() / arrivals
    out['leg_km'] = legs.mean()
    out['fulfil'] = np.mean([o.delivery_time - o.arrival_time for o in done])
    out['fulfil_p90'] = np.percentile([o.delivery_time - o.arrival_time for o in done], 90)
    assigned = [o for o in cohort if o.assignment_time is not None]
    out['assign_wait'] = np.mean([o.assignment_time - o.arrival_time for o in assigned])
    out['pickup'] = np.mean([o.pickup_time - o.assignment_time for o in done])
    out['delivered'] = len(done) / len(cohort)
    # customer welfare per ARRIVING customer (expected true utility, km-equivalents)
    rest = rep['repositories']['restaurant'].find_all()
    rest_loc = np.array([r.location for r in rest])
    rest_price = np.array([r.price for r in rest])
    rest_ids = [r.restaurant_id for r in rest]
    locs = [o.customer_location for o in cohort] + [l['customer_location'] for l in lost_c]
    shown = [set(o.display_decision['shown']) if o.display_decision else None for o in cohort] + \
            [set(l['display_decision']['shown']) if l['display_decision'] else None for l in lost_c]
    out['cust_util_km'] = float(np.mean(expected_welfare_km(locs, shown, rest_loc, rest_price,
                                                            rest_ids, u0, eps)))
    out['imm_rate'] = np.mean([o.arrival_state == 'immediate' for o in cohort])
    a = np.array([o.arrival_time for o in cohort])
    s = np.array([o.assignment_time if o.assignment_time is not None else np.inf for o in cohort])
    grid = np.arange(WARMUP, end, 1.0)
    unassigned = np.array([np.sum((a <= t) & (s > t)) for t in grid])
    out['backlog'] = unassigned.mean()
    out['backlog_slope'] = np.polyfit(grid, unassigned, 1)[0]
    out['backlog_end'] = int(unassigned[-1])
    snaps = [x for x in rep['system_snapshots'] if x['timestamp'] >= WARMUP]
    out['utilization'] = np.mean([x['driver_utilization'] for x in snaps])
    out['active_drivers'] = np.mean([x['active_drivers'] for x in snaps])
    out['idle_share_time'] = np.mean([x['available_drivers'] > 0 for x in snaps])
    dd = [o.display_decision for o in cohort if o.display_decision is not None] + \
         [l['display_decision'] for l in lost_c if l['display_decision'] is not None]
    if dd:
        out['num_shown'] = np.mean([d['num_shown'] for d in dd])
        out['nearest_shown'] = np.mean([d['nearest_shown'] for d in dd])
    out['delivered_per_min'] = len(done) / (end - WARMUP)
    return out


def run_cell(key, cfg, reps, u0):
    quiet_logging()
    runner = SimulationRunner(get_infrastructure())
    exp = ExperimentConfig(simulation_duration=DURATION, num_replications=reps,
                           operational_master_seed=MASTER_SEED, collection_interval=1.0)
    results = runner.run_experiment(operational_config=cfg, experiment_config=exp,
                                    scoring_config=ScoringConfig())
    return key, [summarize(r, u0, cfg.hidden_visibility) for r in results]
