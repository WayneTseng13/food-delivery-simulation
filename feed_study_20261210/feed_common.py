"""
Shared settings for the minimal feed-curation study (Dec 2026).

Model (one customer kind):
    U_ij = -beta * d_ij - gamma * p_j + ln w(position of j) + Gumbel
Feed: the customer's M most likely restaurants (no display effects) are the
candidates and fill positions 1..M with weights POSITION_WEIGHTS; the policy
decides their order. All other restaurants get weight 1.
Platform value of an order: v_ij = lam * p_j - c_ij (c = fleet km, idle-driver aware).

All parameter values live here so calibration and study scripts never retype them.
BETA is filled in from feed_calibration.py's output (calibration_results.json).
"""
import os
import sys
import json
import math

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Layout (unchanged from all earlier studies)
AREA = 10.0
NUM_RESTAURANTS = 10
DRIVER_SPEED = 0.5            # km/min
STRUCTURAL_SEED = 42

# Prices: evenly spaced, assignment to restaurants by a fixed permutation seed
# (chosen before any result was seen).
PRICE_LOW = 10.0
PRICE_HIGH = 30.0
PRICE_SEED = 1

# Behavioural anchors
P_NEAREST_TARGET = 0.40       # share ordering from their nearest restaurant, no display effects
CHEAPER_10_SHARE = 0.73       # at equal distance, a $10-cheaper restaurant is chosen 73% of the time
GAMMA = round(math.log(CHEAPER_10_SHARE / (1 - CHEAPER_10_SHARE)) / 10.0, 4)   # per $

# Feed: first screen of 4 cards, attention w_m = 1 + (2 - 1) * 0.5^(m-1)
POSITION_WEIGHTS = (2.0, 1.5, 1.25, 1.125)

# Simulation design (same as the Sep-Nov 2026 studies)
RATIOS = [7.0, 10.0]          # mean driver inter-arrival (min); orders arrive every 1 min on average
DURATION = 2000
WARMUP = 500
MASTER_SEED = 42
PAIRING = dict(pairing_enabled=True, restaurants_proximity_threshold=4.0,
               customers_proximity_threshold=3.0)
SERVICE = dict(mean_service_duration=100, service_duration_std_dev=60,
               min_service_duration=30, max_service_duration=200)

CALIBRATION_FILE = os.path.join(HERE, 'results', 'calibration_results.json')


def load_calibration():
    with open(CALIBRATION_FILE) as f:
        return json.load(f)
