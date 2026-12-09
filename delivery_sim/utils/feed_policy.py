"""
Feed curation: the platform orders a ranked feed for each arriving customer.

Display model
-------------
The customer's M most likely restaurants (their own choice probabilities with no
display effects) form the candidate set ("retrieve, then rank"). The candidates
fill positions 1..M, and position m multiplies the restaurant's choice odds by
position_weights[m-1]. Every other restaurant keeps weight 1. The policy only
decides the ORDER of the candidates. M = len(position_weights).

Why a candidate set: in a multiplicative-boost model with fixed demand, showing
a restaurant nobody wants costs nothing, so an unrestricted optimizer parks
boosted positions on irrelevant restaurants. Real platforms retrieve relevant
restaurants first and rank only those.

Orderings (mode)
----------------
    'random'          uniform random order of the candidates (neutral reference);
                      the ONLY mode that consumes randomness (its own stream).
    'customer_first'  candidates by the customer's own probability (most likely first).
    'greedy'          candidates by platform value v_j = lam * price_j - c_j.
    'aware'           the order of the candidates that maximizes the platform's
                      expected value sum_j P_j(order) v_j, found by checking all
                      M! orders (exact; 24 orders for M = 4).

c_j is the fleet-km cost of serving the order from restaurant j, identical to
CurationPolicy._cost_of: nearest idle driver -> j -> customer when an idle
driver exists, otherwise j -> customer.

The platform's model of the customer is the TRUE choice model (same beta, gamma):
a best case for the choice-aware rule.
"""

import itertools

from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel


def fleet_cost(restaurant, customer_location, idle_drivers):
    """Fleet km to serve an order from `restaurant` (same as CurationPolicy._cost_of)."""
    r_c = calculate_distance(restaurant.location, customer_location)
    if idle_drivers:
        r_d = min(calculate_distance(restaurant.location, d.location) for d in idle_drivers)
        return r_d + r_c
    return r_c


class FeedPolicy:

    VALID_MODES = ('random', 'customer_first', 'greedy', 'aware')

    def __init__(self, restaurant_repository, driver_repository, config, ordering_stream):
        self.restaurant_repository = restaurant_repository
        self.driver_repository = driver_repository
        self.mode = config.feed_policy
        if self.mode not in self.VALID_MODES:
            raise ValueError(f"feed_policy must be one of {self.VALID_MODES}, got {self.mode!r}")
        self.lam = config.feed_lambda
        self.position_weights = tuple(config.feed_position_weights)
        self.m = len(self.position_weights)
        self.ordering_stream = ordering_stream
        self.platform_choice = CustomerChoiceModel(
            beta=config.customer_distance_sensitivity, b=0.0, selection_stream=None,
            price_sensitivity=config.customer_price_sensitivity)
        self.permutations = list(itertools.permutations(range(self.m)))

    def _expected_value(self, base_odds, values, candidates, order):
        """Expected platform value when candidates[order[k]] is placed at position k+1."""
        num = 0.0
        den = 0.0
        placed = set()
        for k, ci in enumerate(order):
            j = candidates[ci]
            o = base_odds[j] * self.position_weights[k]
            num += o * values[j]
            den += o
            placed.add(j)
        for j in range(len(base_odds)):
            if j not in placed:
                num += base_odds[j] * values[j]
                den += base_odds[j]
        return num / den

    def rank(self, customer_location):
        """
        Returns (display_weights, decision).
            display_weights: {restaurant_id: position weight} for the candidates.
            decision: diagnostics stamped on the order.
        """
        restaurants = self.restaurant_repository.find_all()
        n = len(restaurants)
        if self.m > n:
            raise ValueError(f"{self.m} feed positions but only {n} restaurants")
        probs = self.platform_choice.choice_probabilities(customer_location, restaurants, None)
        # candidates: M most likely, ties broken by restaurant order (stable sort)
        by_prob = sorted(range(n), key=lambda j: -probs[j])
        candidates = by_prob[:self.m]

        idle = self.driver_repository.find_available_drivers()
        branch = 'immediate' if idle else 'queued'
        values = [self.lam * (r.price if r.price is not None else 0.0)
                  - fleet_cost(r, customer_location, idle) for r in restaurants]

        greedy_order = tuple(sorted(range(self.m), key=lambda ci: -values[candidates[ci]]))

        if self.mode == 'random':
            order = tuple(int(x) for x in self.ordering_stream.permutation(self.m))
        elif self.mode == 'customer_first':
            order = tuple(range(self.m))
        elif self.mode == 'greedy':
            order = greedy_order
        else:  # aware: exact search over all M! orders
            best_val = None
            order = None
            for perm in self.permutations:
                val = self._expected_value(probs, values, candidates, perm)
                if best_val is None or val > best_val + 1e-12:
                    best_val = val
                    order = perm

        ranked_ids = [restaurants[candidates[ci]].restaurant_id for ci in order]
        display_weights = {rid: w for rid, w in zip(ranked_ids, self.position_weights)}
        decision = {
            'mode': self.mode,
            'branch': branch,
            'ranking': ranked_ids,
            'greedy_ranking': [restaurants[candidates[ci]].restaurant_id for ci in greedy_order],
            'top_agrees_with_greedy': order[0] == greedy_order[0],
            'ranking_agrees_with_greedy': tuple(order) == greedy_order,
            'nearest_id': min(restaurants, key=lambda r: calculate_distance(r.location, customer_location)).restaurant_id,
        }
        return display_weights, decision
