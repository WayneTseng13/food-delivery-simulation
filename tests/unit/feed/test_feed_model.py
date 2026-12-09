"""
Tests for the feed model (Dec 2026): price-aware choice model, display weights,
FeedPolicy orderings, RNG neutrality, config validation, and an end-to-end run.

Run: python -m pytest tests/unit/feed -q
"""
import itertools
import math
import types

import numpy as np
import pytest

from delivery_sim.entities.restaurant import Restaurant
from delivery_sim.repositories.restaurant_repository import RestaurantRepository
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel
from delivery_sim.utils.feed_policy import FeedPolicy, fleet_cost
from delivery_sim.utils.curation_policy import CurationPolicy
from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.restaurant_pricing import evenly_spaced_prices, assign_evenly_spaced_prices
from delivery_sim.simulation.configuration import OperationalConfig

WEIGHTS = (2.0, 1.5, 1.25, 1.125)


class FakeDriverRepo:
    def __init__(self, locations):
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


def feed_config(mode, lam=0.0, beta=0.6, gamma=0.1):
    return types.SimpleNamespace(feed_policy=mode, feed_lambda=lam, feed_position_weights=WEIGHTS,
                                 customer_distance_sensitivity=beta,
                                 customer_price_sensitivity=gamma)


# ---------------- choice model ----------------

def test_price_and_display_weights_match_formula():
    repo = make_repo()
    rest = repo.find_all()
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    c = [3.0, 4.0]
    w = {'R2': 2.0, 'R5': 1.5}
    probs = cm.choice_probabilities(c, rest, None, w)
    odds = [math.exp(-0.6 * calculate_distance(r.location, c) - 0.1 * r.price) * w.get(r.restaurant_id, 1.0)
            for r in rest]
    expected = [o / sum(odds) for o in odds]
    assert np.allclose(probs, expected, atol=1e-12)


def test_gamma_zero_no_weights_is_distance_only():
    repo = make_repo()
    rest = repo.find_all()
    c = [5.0, 1.0]
    a = CustomerChoiceModel(0.6, math.log(2), None).choice_probabilities(c, rest, 'R3')
    b = CustomerChoiceModel(0.6, math.log(2), None, price_sensitivity=0.0).choice_probabilities(c, rest, 'R3', None)
    assert a == b
    odds = [math.exp(-0.6 * calculate_distance(r.location, c)) * (2.0 if r.restaurant_id == 'R3' else 1.0)
            for r in rest]
    assert np.allclose(a, [o / sum(odds) for o in odds], atol=1e-12)


def test_unit_weights_equal_no_weights():
    repo = make_repo()
    rest = repo.find_all()
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    a = cm.choice_probabilities([2, 2], rest, None)
    b = cm.choice_probabilities([2, 2], rest, None, {r.restaurant_id: 1.0 for r in rest})
    assert a == b


def test_missing_price_raises():
    repo = RestaurantRepository()
    repo.add(Restaurant('R1', [1, 1]))
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    with pytest.raises(ValueError):
        cm.choice_probabilities([0, 0], repo.find_all(), None)


def test_prices_evenly_spaced_and_seeded():
    p1 = evenly_spaced_prices(10, 10, 30, 1)
    p2 = evenly_spaced_prices(10, 10, 30, 1)
    assert p1 == p2
    assert sorted(p1) == pytest.approx(list(np.linspace(10, 30, 10)))


# ---------------- feed policy ----------------

def test_fleet_cost_matches_curation_policy():
    repo = make_repo()
    drivers = FakeDriverRepo([[1, 1], [8, 2]]).find_available_drivers()
    for r in repo.find_all():
        for idle in (drivers, []):
            assert fleet_cost(r, [4, 6], idle) == CurationPolicy._cost_of(None, r, [4, 6], idle)


def test_candidates_are_top_m_and_customer_first_order():
    repo = make_repo()
    pol = FeedPolicy(repo, FakeDriverRepo([]), feed_config('customer_first'), ordering_stream=None)
    c = [6.0, 3.0]
    weights, dec = pol.rank(c)
    probs = pol.platform_choice.choice_probabilities(c, repo.find_all(), None)
    top = [repo.find_all()[j].restaurant_id for j in np.argsort(-np.array(probs), kind='stable')[:4]]
    assert dec['ranking'] == top
    assert weights == dict(zip(top, WEIGHTS))


def test_greedy_lambda0_queued_sorts_candidates_by_distance():
    repo = make_repo()
    pol = FeedPolicy(repo, FakeDriverRepo([]), feed_config('greedy', lam=0.0), ordering_stream=None)
    c = [2.0, 7.0]
    _, dec = pol.rank(c)
    d = {r.restaurant_id: calculate_distance(r.location, c) for r in repo.find_all()}
    assert [d[x] for x in dec['ranking']] == sorted(d[x] for x in dec['ranking'])


@pytest.mark.parametrize("lam,idle", [(0.0, []), (0.15, []), (0.15, [[1, 9], [7, 7]]), (1000.0, [[5, 5]])])
def test_aware_is_best_of_all_orders(lam, idle):
    repo = make_repo(seed=3)
    rest = repo.find_all()
    drivers = FakeDriverRepo(idle)
    pol = FeedPolicy(repo, drivers, feed_config('aware', lam=lam), ordering_stream=None)
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    rng = np.random.default_rng(7)
    for _ in range(25):
        c = rng.uniform(0, 10, 2).tolist()
        weights, dec = pol.rank(c)
        v = {r.restaurant_id: lam * r.price - fleet_cost(r, c, drivers.find_available_drivers()) for r in rest}

        def value(w):
            P = cm.choice_probabilities(c, rest, None, w)
            return sum(p * v[r.restaurant_id] for p, r in zip(P, rest))
        chosen = value(weights)
        for perm in itertools.permutations(dec['ranking']):
            assert chosen >= value(dict(zip(perm, WEIGHTS))) - 1e-10


def test_random_mode_uses_only_its_stream():
    repo = make_repo()
    stream = np.random.RandomState(5)
    state_before = stream.get_state()[1].copy()
    for mode in ('customer_first', 'greedy', 'aware'):
        pol = FeedPolicy(repo, FakeDriverRepo([]), feed_config(mode, lam=0.1), ordering_stream=stream)
        pol.rank([3, 3])
    assert np.array_equal(stream.get_state()[1], state_before)
    pol = FeedPolicy(repo, FakeDriverRepo([]), feed_config('random'), ordering_stream=stream)
    orders = {tuple(pol.rank([3, 3])[1]['ranking']) for _ in range(200)}
    assert len(orders) == 24          # all 4! orders occur


# ---------------- config ----------------

def _base_kwargs():
    return dict(mean_order_inter_arrival_time=1.0, mean_driver_inter_arrival_time=7.0,
                pairing_enabled=True, restaurants_proximity_threshold=4.0,
                customers_proximity_threshold=3.0, mean_service_duration=100,
                service_duration_std_dev=60, min_service_duration=30, max_service_duration=200)


def test_config_rejects_feed_plus_slot():
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), curation_policy='operational', feed_policy='greedy')


def test_config_rejects_bad_feed_values():
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), feed_policy='nonsense')
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), feed_policy='greedy', feed_lambda=-1)
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), customer_price_sensitivity=-0.1)


# ---------------- end to end ----------------

@pytest.mark.parametrize("mode", [None, 'random', 'customer_first', 'greedy', 'aware'])
def test_end_to_end_short_run(mode):
    from delivery_sim.simulation.configuration import (StructuralConfig, ExperimentConfig,
                                                       ScoringConfig, LoggingConfig)
    from delivery_sim.infrastructure.infrastructure import Infrastructure
    from delivery_sim.infrastructure.infrastructure_analyzer import InfrastructureAnalyzer
    from delivery_sim.simulation.simulation_runner import SimulationRunner
    from delivery_sim.utils.logging_system import configure_logging
    configure_logging(LoggingConfig(console_level="ERROR"))
    infra = Infrastructure(StructuralConfig(10, 10, 0.5), 42)
    assign_evenly_spaced_prices(infra.get_restaurant_repository(), 10.0, 30.0, 1)
    InfrastructureAnalyzer(infra).analyze_complete_infrastructure()
    cfg = OperationalConfig(**_base_kwargs(), customer_distance_sensitivity=0.6,
                            customer_price_sensitivity=0.1, feed_policy=mode, feed_lambda=0.15)
    res = SimulationRunner(infra).run_experiment(
        operational_config=cfg,
        experiment_config=ExperimentConfig(simulation_duration=300, num_replications=1,
                                           operational_master_seed=42),
        scoring_config=ScoringConfig())
    orders = res[0]['repositories']['order'].find_all()
    assert len(orders) > 200
    assert all(o.restaurant_price is not None for o in orders)
    if mode is None:
        assert all(o.feed_decision is None for o in orders)
    else:
        assert all(o.feed_decision['mode'] == mode for o in orders)
        pos = [o.feed_decision['chosen_position'] for o in orders]
        assert all(p in (None, 1, 2, 3, 4) for p in pos)
        assert sum(p == 1 for p in pos) > sum(p == 4 for p in pos)   # top position is chosen most
