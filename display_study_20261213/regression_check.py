"""
Bit-for-bit regression check for the display-curation additions (Dec 2026).

Runs a fixed set of existing configurations (single slot, feed orderings, no
curation) with every new feature at its default (off), and records every order's
full trajectory. Run once on the parent commit ('baseline') and once on the new
code ('compare'); compare reports any difference.

    python regression_check.py baseline   -> results/regression_baseline.pkl
    python regression_check.py compare    -> compares against the baseline
"""
import os
import sys
import pickle

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from delivery_sim.simulation.configuration import (StructuralConfig, OperationalConfig,
                                                   ExperimentConfig, LoggingConfig, ScoringConfig)
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

BASELINE = os.path.join(HERE, 'results', 'regression_baseline.pkl')
PAIRING = dict(pairing_enabled=True, restaurants_proximity_threshold=4.0,
               customers_proximity_threshold=3.0)
SERVICE = dict(mean_service_duration=100, service_duration_std_dev=60,
               min_service_duration=30, max_service_duration=200)


def infra(prices):
    i = Infrastructure(StructuralConfig(10.0, 10, 0.5), 42)
    if prices:
        assign_evenly_spaced_prices(i.get_restaurant_repository(), 10.0, 30.0, 1)
    InfrastructureAnalyzer(i).analyze_complete_infrastructure()
    return i


def configs():
    base = dict(mean_order_inter_arrival_time=1.0, mean_driver_inter_arrival_time=8.0,
                **PAIRING, **SERVICE)
    return {
        'U_uniform': (False, OperationalConfig(**base)),
        'U_beta': (False, OperationalConfig(**base, customer_distance_sensitivity=0.6)),
        'slot_operational': (False, OperationalConfig(**base, curation_policy='operational',
                                                      customer_distance_sensitivity=0.6,
                                                      recommendation_boost=0.69)),
        'slot_aware_blend': (False, OperationalConfig(**base, curation_policy='aware',
                                                      featured_restaurant_id='R3',
                                                      curation_lambda=1.0,
                                                      customer_distance_sensitivity=0.6,
                                                      recommendation_boost=0.69)),
        'feed_random': (True, OperationalConfig(**base, customer_distance_sensitivity=0.6,
                                                customer_price_sensitivity=0.1,
                                                feed_policy='random')),
        'feed_greedy': (True, OperationalConfig(**base, customer_distance_sensitivity=0.6,
                                                customer_price_sensitivity=0.1,
                                                feed_policy='greedy', feed_lambda=0.15)),
        'feed_aware': (True, OperationalConfig(**base, customer_distance_sensitivity=0.6,
                                               customer_price_sensitivity=0.1,
                                               feed_policy='aware', feed_lambda=0.15)),
    }


def trajectory(rep):
    rows = []
    for o in rep['repositories']['order'].find_all():
        rows.append((o.order_id, o.arrival_time, tuple(o.restaurant_location),
                     tuple(o.customer_location), o.assignment_time, o.pickup_time,
                     o.delivery_time, o.restaurant_price, o.customer_complied))
    drivers = [(d.driver_id, d.login_time, tuple(d.location))
               for d in rep['repositories']['driver'].find_all()]
    return rows, drivers


def run_all():
    configure_logging(LoggingConfig(console_level="ERROR"))
    out = {}
    for name, (prices, cfg) in configs().items():
        runner = SimulationRunner(infra(prices))
        exp = ExperimentConfig(simulation_duration=600, num_replications=2,
                               operational_master_seed=42, collection_interval=1.0)
        reps = runner.run_experiment(operational_config=cfg, experiment_config=exp,
                                     scoring_config=ScoringConfig())
        out[name] = [trajectory(r) for r in reps]
        print(f"{name}: {[len(t[0]) for t in out[name]]} orders", flush=True)
    return out


if __name__ == '__main__':
    mode = sys.argv[1]
    res = run_all()
    if mode == 'baseline':
        os.makedirs(os.path.dirname(BASELINE), exist_ok=True)
        with open(BASELINE, 'wb') as f:
            pickle.dump(res, f)
        print('baseline written')
    else:
        with open(BASELINE, 'rb') as f:
            base = pickle.load(f)
        bad = [k for k in base if base[k] != res[k]]
        print('IDENTICAL: all configurations' if not bad else f'DIFFERENCES in: {bad}')
