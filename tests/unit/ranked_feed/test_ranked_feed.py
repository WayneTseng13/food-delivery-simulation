"""
Tests for the ranked feed v2 (Jan 2027): outside option, platform value, the four
orderings, config validation and short end-to-end runs.

Run: python -m pytest tests/unit/ranked_feed -q
"""
import itertools
import math
import types

import numpy as np
import pytest

from delivery_sim.entities.restaurant import Restaurant
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
from delivery_sim.repositories.restaurant_repository import RestaurantRepository
from delivery_sim.simulation.configuration import (ExperimentConfig, LoggingConfig,
                                                   OperationalConfig, StructuralConfig)
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel
from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.utils.ranked_feed_policy import RankedFeedPolicy, expected_pickup_distance
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

BETA, GAMMA, U0, SCALE = 0.4, 0.085, -3.658, 21.6


class FakeDriverRepo:
    def __init__(self, locations=()):
        self.drivers = [types.SimpleNamespace(location=loc) for loc in locations]

    def find_available_drivers(self):
        return list(self.drivers)


def make_repo(seed=0, n=10):
    rng = np.random.default_rng(seed)
    repo = RestaurantRepository()
    for i in range(n):
        repo.add(Restaurant(f"R{i+1}", rng.uniform(0, 10, 2).tolist()))
    assign_evenly_spaced_prices(repo, 10.0, 30.0, price_seed=seed + 1)
    return repo


def make_policy(mode='choice_aware', theta=0.5, q=0.75, u0=U0, seed=0, n=10, drivers=()):
    config = types.SimpleNamespace(
        ranked_feed_policy=mode, commercial_weight=theta, attention_decay=q,
        outside_option_utility=u0, customer_distance_sensitivity=BETA,
        customer_price_sensitivity=GAMMA, delivery_area_size=10.0)
    return RankedFeedPolicy(make_repo(seed, n), FakeDriverRepo(drivers), config,
                            np.random.RandomState(0), SCALE)


def attractions_of(policy, customer):
    return [math.exp(-BETA * calculate_distance(r.location, customer) - GAMMA * r.price)
            for r in policy.restaurant_repository.find_all()]


# ---------------- outside option ----------------

def test_outside_option_matches_formula():
    rest = make_repo().find_all()
    customer = [3.0, 4.0]
    model = CustomerChoiceModel(BETA, 0.0, None, GAMMA, outside_utility=U0)
    weights = {'R2': 0.5, 'R5': 0.25}
    probs, leave = model.choice_probabilities_with_outside(customer, rest, None, weights)
    odds = [math.exp(-BETA * calculate_distance(r.location, customer) - GAMMA * r.price)
            * weights.get(r.restaurant_id, 1.0) for r in rest]
    total = sum(odds) + math.exp(U0)
    assert np.allclose(probs, [o / total for o in odds], atol=1e-12)
    assert leave == pytest.approx(math.exp(U0) / total)


def test_outside_option_uses_one_draw_and_returns_none_when_leaving():
    rest = make_repo().find_all()
    stream, check = np.random.RandomState(5), np.random.RandomState(5)
    never = CustomerChoiceModel(BETA, 0.0, stream, GAMMA, outside_utility=50.0)
    assert never.select([1.0, 1.0], rest, None) is None
    check.random_sample()
    assert stream.random_sample() == check.random_sample()


def test_without_outside_option_choice_is_unchanged():
    rest = make_repo().find_all()
    a = CustomerChoiceModel(BETA, 0.0, np.random.RandomState(1), GAMMA)
    probs = a.choice_probabilities([2.0, 7.0], rest, None)
    picks = np.random.RandomState(1)
    for _ in range(50):
        assert a.select([2.0, 7.0], rest, None) is rest[picks.choice(len(rest), p=probs)]


# ---------------- platform value ----------------

def test_expected_pickup_matches_random_sampling():
    points = np.random.default_rng(1).uniform(0, 10, (400000, 2))
    for location in ([5.0, 5.0], [0.2, 9.7]):
        sampled = np.linalg.norm(points - np.array(location), axis=1).mean()
        assert expected_pickup_distance(location, 10.0) == pytest.approx(sampled, abs=0.02)
    # known value for the centre of a square with side s: 0.382598 * s
    assert expected_pickup_distance([5.0, 5.0], 10.0) == pytest.approx(3.82598, abs=1e-4)


def test_platform_value_with_and_without_idle_courier():
    customer = [4.0, 6.0]
    drivers = [[1.0, 1.0], [9.0, 8.0]]
    for idle in (drivers, []):
        policy = make_policy(theta=0.25, drivers=idle)
        values = policy.platform_values(customer, policy.driver_repository.find_available_drivers())
        for r, v in zip(policy.restaurant_repository.find_all(), values):
            pickup = (min(calculate_distance(d, r.location) for d in idle) if idle
                      else expected_pickup_distance(r.location, 10.0))
            trip = pickup + calculate_distance(r.location, customer)
            expected = 0.75 * 100 * max(0, 1 - trip / SCALE) + 0.25 * 100 * r.price / 30.0
            assert v == pytest.approx(expected)


def test_closeness_never_goes_below_zero():
    policy = make_policy(theta=0.0)
    policy.distance_scale = 1.0
    assert min(policy.platform_values([0.0, 0.0], [])) == 0.0


# ---------------- orderings ----------------

def test_choice_aware_matches_brute_force():
    # 6 restaurants: all 720 orders, over random customers, theta, q, u0 and couriers
    rng = np.random.default_rng(7)
    for case in range(150):
        drivers = [rng.uniform(0, 10, 2).tolist() for _ in range(rng.integers(0, 3))]
        policy = make_policy(theta=float(rng.uniform()), q=float(rng.uniform(0.3, 1.0)),
                             u0=float(rng.uniform(-6, 0)), seed=case, n=6, drivers=drivers)
        customer = rng.uniform(0, 10, 2).tolist()
        a = attractions_of(policy, customer)
        v = policy.platform_values(customer, policy.driver_repository.find_available_drivers())
        best = max(policy.expected_value(a, v, order) for order in itertools.permutations(range(6)))
        _, decision = policy.rank(customer)
        assert decision['expected_value'] == pytest.approx(best, abs=1e-9)


def test_customer_first_gives_the_highest_conversion():
    policy = make_policy(n=6)
    customer = [3.0, 8.0]
    a = attractions_of(policy, customer)
    best = max(sum(policy.choice_shares(a, order)) for order in itertools.permutations(range(6)))
    first = policy._sorted_by(a)
    assert sum(policy.choice_shares(a, first)) == pytest.approx(best)


def test_equal_values_give_customer_first():
    policy = make_policy()
    a = attractions_of(policy, [3.0, 8.0])
    assert policy.choice_aware_order(a, [50.0] * 10) == policy._sorted_by(a)


def test_large_constant_value_approaches_customer_first():
    policy = make_policy(theta=1.0)
    customer = [3.0, 8.0]
    a = attractions_of(policy, customer)
    v = policy.platform_values(customer, [])
    assert policy.choice_aware_order(a, v) != policy._sorted_by(a)
    assert policy.choice_aware_order(a, [x + 1e6 for x in v]) == policy._sorted_by(a)


def test_greedy_sorts_by_price_when_purely_commercial():
    policy = make_policy('greedy', theta=1.0)
    _, decision = policy.rank([5.0, 5.0])
    price = {r.restaurant_id: r.price for r in policy.restaurant_repository.find_all()}
    shown = [price[i] for i in decision['ranking']]
    assert shown == sorted(shown, reverse=True)


def test_every_restaurant_gets_one_slot_weight():
    for mode in RankedFeedPolicy.VALID_MODES:
        weights, decision = make_policy(mode).rank([2.0, 2.0])
        assert sorted(decision['ranking']) == sorted(weights)
        assert [weights[i] for i in decision['ranking']] == pytest.approx([0.75 ** m for m in range(10)])


def test_flat_attention_makes_the_order_irrelevant():
    for mode in RankedFeedPolicy.VALID_MODES:
        _, decision = make_policy(mode, q=1.0).rank([2.0, 2.0])
        assert decision['steering_share'] == pytest.approx(0.0, abs=1e-12)


def test_only_random_uses_the_ordering_stream():
    for mode in RankedFeedPolicy.VALID_MODES:
        policy = make_policy(mode)
        policy.rank([2.0, 2.0])
        untouched = policy.ordering_stream.random_sample() == np.random.RandomState(0).random_sample()
        assert untouched == (mode != 'random')


def test_recorded_shares_match_the_customer_model():
    # the shares the policy reports must be those the customer really draws from
    policy = make_policy()
    weights, decision = policy.rank([6.0, 1.0])
    customer = CustomerChoiceModel(BETA, 0.0, None, GAMMA, outside_utility=U0)
    _, leave = customer.choice_probabilities_with_outside(
        [6.0, 1.0], policy.restaurant_repository.find_all(), None, weights)
    assert decision['order_probability'] == pytest.approx(1 - leave)


# ---------------- configuration ----------------

BASE = dict(mean_order_inter_arrival_time=1.0, mean_driver_inter_arrival_time=7.0,
            pairing_enabled=True, restaurants_proximity_threshold=4.0,
            customers_proximity_threshold=3.0, mean_service_duration=100,
            service_duration_std_dev=60, min_service_duration=30, max_service_duration=200)


@pytest.mark.parametrize('bad', [
    dict(ranked_feed_policy='aware'), dict(attention_decay=0.0), dict(attention_decay=1.1),
    dict(commercial_weight=-0.1), dict(commercial_weight=1.1),
    dict(ranked_feed_policy='greedy', feed_policy='greedy'),
    dict(ranked_feed_policy='greedy', curation_policy='operational')])
def test_invalid_configurations_are_refused(bad):
    with pytest.raises(ValueError):
        OperationalConfig(**BASE, **bad)


# ---------------- end to end ----------------

def run(mode, duration=400, **extra):
    configure_logging(LoggingConfig(console_level="ERROR"))
    infra = Infrastructure(StructuralConfig(10.0, 10, 0.5), 42)
    assign_evenly_spaced_prices(infra.get_restaurant_repository(), 10.0, 30.0, 1)
    InfrastructureAnalyzer(infra).analyze_complete_infrastructure()
    config = OperationalConfig(**BASE, customer_distance_sensitivity=BETA,
                               customer_price_sensitivity=GAMMA, outside_option_utility=U0,
                               ranked_feed_policy=mode, attention_decay=0.75, **extra)
    return SimulationRunner(infra).run_experiment(config, ExperimentConfig(duration, 1, 42))[0]


def test_end_to_end_counts_orders_and_lost_customers():
    results = {mode: run(mode, commercial_weight=0.5) for mode in RankedFeedPolicy.VALID_MODES}
    arrivals = {}
    for mode, result in results.items():
        orders, lost = result['repositories']['order'].find_all(), result['lost_arrivals']
        assert orders and lost
        assert all(o.feed_decision['mode'] == mode and o.restaurant_price for o in orders)
        arrivals[mode] = sorted([(o.arrival_time, tuple(o.customer_location)) for o in orders]
                                + [(l['arrival_time'], tuple(l['customer_location'])) for l in lost])
    # the same customers arrive under every policy
    assert all(a == arrivals['random'] for a in arrivals.values())
