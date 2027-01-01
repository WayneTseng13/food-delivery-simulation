"""
Settled values for the ranked-feed study (1 Jan 2027). Every script reads them from here.

Customer values are assumptions, not estimates from data. Each one reproduces a stated
behaviour (calibrate.py checks this):
    GAMMA  same distance, $10 cheaper: 70% pick the cheaper restaurant
    BETA   30% choose their nearest restaurant when all ten are equally visible
           (same price, 1 km closer: 60% pick the nearer one)
    U0     90% of customers who want food order under the customer-first feed;
           solved separately for each attention curve q
"""
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
RESULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')

from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
from delivery_sim.simulation.configuration import (LoggingConfig, OperationalConfig,
                                                   StructuralConfig)
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

# Map and prices
AREA, NUM_RESTAURANTS, DRIVER_SPEED, LAYOUT_SEED = 10.0, 10, 0.5, 42
PRICE_LOW, PRICE_HIGH, PRICE_SEED = 10.0, 30.0, 1

# Customers
BETA = 0.4
GAMMA = 0.085
U0 = {0.9: -3.426, 0.85: -3.509, 0.75: -3.658}
MAIN_Q = 0.85   # the curve of the main runs: each slot gets 15% less attention than the one above.
                # Sensitivity values chosen in advance, for later: 0.9 and 0.75

# Platform
THETAS = (0.0, 0.25, 0.5, 0.75, 1.0)
GREEDY_THETA = 0.5          # the one theta of the greedy sub-study: both goals count equally

# Delivery system
ORDER_INTERVAL = 1.0
DELIVERY = dict(pairing_enabled=True, restaurants_proximity_threshold=4.0,
                customers_proximity_threshold=3.0, mean_service_duration=100,
                service_duration_std_dev=60, min_service_duration=30, max_service_duration=200)
# Low and high load, minutes between couriers. Confirmed with this feed by
# load_pilot.py and stability_check.py (high load is busy but does not build up a backlog).
COURIER_INTERVALS = {'low': 7.0, 'high': 10.0}
MASTER_SEED = 42


def build_infrastructure():
    configure_logging(LoggingConfig(console_level="ERROR"))
    infrastructure = Infrastructure(StructuralConfig(AREA, NUM_RESTAURANTS, DRIVER_SPEED), LAYOUT_SEED)
    assign_evenly_spaced_prices(infrastructure.get_restaurant_repository(),
                                PRICE_LOW, PRICE_HIGH, PRICE_SEED)
    InfrastructureAnalyzer(infrastructure).analyze_complete_infrastructure()
    return infrastructure


def make_config(mode, q, courier_interval, theta=0.0):
    return OperationalConfig(mean_order_inter_arrival_time=ORDER_INTERVAL,
                             mean_driver_inter_arrival_time=courier_interval, **DELIVERY,
                             customer_distance_sensitivity=BETA, customer_price_sensitivity=GAMMA,
                             outside_option_utility=U0[q], ranked_feed_policy=mode,
                             attention_decay=q, commercial_weight=theta)
