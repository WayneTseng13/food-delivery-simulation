"""
Tests for display control (Dec 2026): outside option in the choice model,
hidden restaurants (display weight epsilon, including 0), AssortmentPolicy
('radius' and 'value'), config validation, and end-to-end runs with lost arrivals.

Run: python -m pytest tests/unit/display -q
"""
import itertools
import math
import types

import numpy as np
import pytest

from delivery_sim.entities.restaurant import Restaurant
from delivery_sim.repositories.restaurant_repository import RestaurantRepository
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel
from delivery_sim.utils.assortment_policy import AssortmentPolicy
from delivery_sim.utils.feed_policy import fleet_cost
from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices
from delivery_sim.simulation.configuration import OperationalConfig


class FakeDriverRepo:
    def __init__(self, locations):
        self.drivers = [types.SimpleNamespace(location=loc) for loc in locations]

    def find_available_drivers(self):
        return list(self.drivers)


def make_repo(seed=0, n=8):
    rng = np.random.default_rng(seed)
    repo = RestaurantRepository()
    for i in range(n):
        repo.add(Restaurant(f"R{i+1}", rng.uniform(0, 10, 2).tolist()))
    assign_evenly_spaced_prices(repo, 10.0, 30.0, price_seed=seed + 1)
    return repo


def assortment_config(mode, eps=0.1, radius=None, rho=0.0, u0=-3.0, beta=0.6, gamma=0.1):
    return types.SimpleNamespace(assortment_policy=mode, hidden_visibility=eps,
                                 assortment_radius=radius, assortment_fleet_price=rho,
                                 outside_option_utility=u0,
                                 customer_distance_sensitivity=beta,
                                 customer_price_sensitivity=gamma)


# ---------------- choice model: outside option and hidden restaurants ----------------

def test_outside_option_matches_formula():
    rest = make_repo().find_all()
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1, outside_utility=-2.5)
    c = [3.0, 4.0]
    w = {r.restaurant_id: (1.0 if i < 3 else 0.2) for i, r in enumerate(rest)}
    probs, p0 = cm.choice_probabilities_with_outside(c, rest, None, w)
    odds = [math.exp(-0.6 * calculate_distance(r.location, c) - 0.1 * r.price) * w[r.restaurant_id]
            for r in rest]
    total = sum(odds) + math.exp(-2.5)
    assert np.allclose(probs, [o / total for o in odds], atol=1e-12)
    assert abs(p0 - math.exp(-2.5) / total) < 1e-12
    assert abs(sum(probs) + p0 - 1.0) < 1e-12


def test_outside_option_does_not_change_conditional_choice():
    # IIA: among customers who order, shares are the same as without the outside option.
    rest = make_repo().find_all()
    c = [6.0, 2.0]
    a = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1).choice_probabilities(c, rest, None)
    probs, p0 = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1,
                                    outside_utility=-1.0).choice_probabilities_with_outside(c, rest)
    assert np.allclose(a, [p / (1 - p0) for p in probs], atol=1e-12)


def test_zero_weight_cannot_be_chosen():
    rest = make_repo().find_all()
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    w = {rest[0].restaurant_id: 0.0}
    probs = cm.choice_probabilities([1.0, 1.0], rest, None, w)
    assert probs[0] == 0.0 and abs(sum(probs) - 1) < 1e-12


def test_select_returns_none_when_customer_leaves():
    rest = make_repo().find_all()
    rng = np.random.default_rng(0)
    cm = CustomerChoiceModel(0.6, 0.0, rng, price_sensitivity=0.1, outside_utility=50.0)
    assert all(cm.select([5, 5], rest, None) is None for _ in range(20))
    cm2 = CustomerChoiceModel(0.6, 0.0, rng, price_sensitivity=0.1, outside_utility=-50.0)
    assert all(cm2.select([5, 5], rest, None) is not None for _ in range(20))


def test_outside_option_off_is_old_path():
    # Same stream state -> same draw as before the extension.
    rest = make_repo().find_all()
    a = CustomerChoiceModel(0.6, 0.0, np.random.default_rng(3), price_sensitivity=0.1)
    picks = [a.select([2, 7], rest, None).restaurant_id for _ in range(50)]
    rng = np.random.default_rng(3)
    cm = CustomerChoiceModel(0.6, 0.0, None, price_sensitivity=0.1)
    p = cm.choice_probabilities([2, 7], rest, None)
    old = [rest[rng.choice(len(rest), p=p)].restaurant_id for _ in range(50)]
    assert picks == old


# ---------------- AssortmentPolicy ----------------

def test_radius_shows_within_radius_and_nearest():
    repo = make_repo()
    rest = repo.find_all()
    pol = AssortmentPolicy(repo, FakeDriverRepo([]), assortment_config('radius', eps=0.1, radius=3.0))
    for c in ([1, 1], [5, 5], [9.5, 0.5]):
        w, d = pol.show(c)
        dist = {r.restaurant_id: calculate_distance(r.location, c) for r in rest}
        near = min(dist, key=dist.get)
        expected = {rid for rid, x in dist.items() if x <= 3.0} | {near}
        assert set(d['shown']) == expected
        assert all(w[rid] == (1.0 if rid in expected else 0.1) for rid in w)


def _brute_force_best(repo, drivers, cfg, c):
    rest = repo.find_all()
    idle = drivers.find_available_drivers()
    cm = CustomerChoiceModel(cfg.customer_distance_sensitivity, 0.0, None,
                             price_sensitivity=cfg.customer_price_sensitivity,
                             outside_utility=cfg.outside_option_utility)
    values = [r.price - cfg.assortment_fleet_price * fleet_cost(r, c, idle) for r in rest]
    w0 = {r.restaurant_id: cfg.hidden_visibility for r in rest}
    probs0, _ = cm.choice_probabilities_with_outside(c, rest, None, w0)
    v_empty = sum(p * v for p, v in zip(probs0, values))
    if max(values) <= v_empty:
        return None      # degenerate: the platform would rather show nothing (see module doc)
    best = -1e18
    for k in range(1, len(rest) + 1):
        for S in itertools.combinations(range(len(rest)), k):
            ids = {rest[j].restaurant_id for j in S}
            w = {r.restaurant_id: (1.0 if r.restaurant_id in ids else cfg.hidden_visibility) for r in rest}
            probs, _ = cm.choice_probabilities_with_outside(c, rest, None, w)
            best = max(best, sum(p * v for p, v in zip(probs, values)))
    return best


@pytest.mark.parametrize("rho,eps,idle", [(0.0, 0.1, False), (2.0, 0.1, False), (4.0, 0.0, False),
                                          (2.0, 0.3, True), (8.0, 0.1, True)])
def test_value_policy_is_exact_optimum(rho, eps, idle):
    repo = make_repo(seed=2)
    drivers = FakeDriverRepo([[2.0, 3.0], [8.0, 8.0]] if idle else [])
    cfg = assortment_config('value', eps=eps, rho=rho, u0=-4.0)
    pol = AssortmentPolicy(repo, drivers, cfg)
    rng = np.random.default_rng(7)
    for _ in range(6):
        c = rng.uniform(0, 10, 2).tolist()
        _, d = pol.show(c)
        best = _brute_force_best(repo, drivers, cfg, c)
        if best is not None:
            assert d['expected_value'] >= best - 1e-9
        assert d['num_shown'] >= 1


def test_value_policy_rho_zero_shows_most_expensive_first():
    repo = make_repo(seed=4)
    pol = AssortmentPolicy(repo, FakeDriverRepo([]), assortment_config('value', rho=0.0, u0=-4.0))
    _, d = pol.show([5.0, 5.0])
    prices = {r.restaurant_id: r.price for r in repo.find_all()}
    shown_min = min(prices[i] for i in d['shown'])
    assert all(prices[i] < shown_min for i in prices if i not in d['shown'])


# ---------------- config ----------------

def _base_kwargs():
    return dict(mean_order_inter_arrival_time=1.0, mean_driver_inter_arrival_time=8.0,
                pairing_enabled=True, restaurants_proximity_threshold=4.0,
                customers_proximity_threshold=3.0, mean_service_duration=100,
                service_duration_std_dev=60, min_service_duration=30, max_service_duration=200)


def test_config_validation():
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), assortment_policy='bogus')
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), assortment_policy='radius')          # no radius
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), assortment_policy='value', feed_policy='random')
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), assortment_policy='value', hidden_visibility=1.5)
    with pytest.raises(ValueError):
        OperationalConfig(**_base_kwargs(), assortment_policy='value', assortment_fleet_price=-1)
    cfg = OperationalConfig(**_base_kwargs())
    assert cfg.outside_option_utility is None and cfg.assortment_policy is None


# ---------------- end to end ----------------

@pytest.mark.parametrize("mode", [None, 'radius', 'value'])
def test_end_to_end_with_outside_option(mode):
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
    extra = {'radius': dict(assortment_radius=3.0), 'value': dict(assortment_fleet_price=2.0)}.get(mode, {})
    cfg = OperationalConfig(**_base_kwargs(), customer_distance_sensitivity=0.6,
                            customer_price_sensitivity=0.1, outside_option_utility=-3.0,
                            assortment_policy=mode, hidden_visibility=0.1, **extra)
    res = SimulationRunner(infra).run_experiment(
        operational_config=cfg,
        experiment_config=ExperimentConfig(simulation_duration=300, num_replications=1,
                                           operational_master_seed=42),
        scoring_config=ScoringConfig())
    orders = res[0]['repositories']['order'].find_all()
    lost = res[0]['lost_arrivals']
    assert len(orders) > 100 and len(lost) > 0
    assert all(l['arrival_time'] <= 300 for l in lost)
    if mode is None:
        assert all(o.display_decision is None for o in orders)
    else:
        assert all(o.display_decision['mode'] == mode for o in orders)
        assert all(l['display_decision']['mode'] == mode for l in lost)
