# delivery_sim/utils/ranked_feed_policy.py
"""
Ranked feed: the platform orders ALL restaurants in one list for each arriving
customer (v2 feed, Jan 2027).

Attention
---------
Slot m multiplies a restaurant's choice odds by w_m = q ** (m - 1), the same for
every customer. q = 1 means the order has no effect; a smaller q means the top of
the list gets more of the attention. The customer may also leave without ordering
(config.outside_option_utility).

Platform value of an order
--------------------------
    V_j = (1 - theta) * C_j + theta * R_j          (a customer who leaves scores 0)

    C_j = 100 * max(0, 1 - trip_j / distance_scale)     closeness
    R_j = 100 * price_j / highest menu price            revenue

theta (commercial_weight) runs from 0, purely operational, to 1, purely
commercial. trip_j is always a FULL courier trip, pickup plus delivery:
    a courier is idle    -> pickup = the drive of the nearest idle courier
    no courier is idle   -> pickup = the restaurant's average distance from a
                            random point of the area, because nobody knows yet
                            which courier will take the order
distance_scale is the dispatcher's own scale (max_distance_ratio_multiplier x
typical distance), so the feed and the dispatcher judge distance the same way.
The score is only used for ranking; the simulation always drives the real distances.

Orderings (mode)
----------------
    'random'          a random order (the only mode that uses random numbers)
    'customer_first'  by the customer's own attraction a_j, highest first
    'greedy'          by platform value V_j, highest first; ignores customer choice
    'choice_aware'    the order that maximises the expected V of this arrival,
                          E[V] = sum_j w_j a_j V_j / (sum_j w_j a_j + h)
                      with a_j = exp(-beta * distance - gamma * price), h = exp(u0).
                      Found exactly by Dinkelbach's method: sort by a_j * (V_j - bar),
                      set the bar to the E[V] of that order, repeat until it stops rising.

The platform is assumed to know the customer's true choice model.
"""

import math
from functools import lru_cache

import numpy as np

from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel


@lru_cache(maxsize=None)
def _mean_distance_from_random_point(x, y, area_size, cells=400):
    # Midpoint rule on a fine grid: no random numbers, error far below 1 metre.
    centers = (np.arange(cells) + 0.5) * area_size / cells
    dx = centers[:, None] - x
    dy = centers[None, :] - y
    return float(np.sqrt(dx ** 2 + dy ** 2).mean())


def expected_pickup_distance(location, area_size):
    """Average distance (km) from a uniformly random point of the square area to `location`."""
    return _mean_distance_from_random_point(float(location[0]), float(location[1]), float(area_size))


class RankedFeedPolicy:

    VALID_MODES = ('random', 'customer_first', 'greedy', 'choice_aware')

    def __init__(self, restaurant_repository, driver_repository, config, ordering_stream,
                 distance_scale):
        self.restaurant_repository = restaurant_repository
        self.driver_repository = driver_repository
        self.ordering_stream = ordering_stream
        self.mode = config.ranked_feed_policy
        if self.mode not in self.VALID_MODES:
            raise ValueError(f"ranked_feed_policy must be one of {self.VALID_MODES}, got {self.mode!r}")
        self.theta = config.commercial_weight
        self.distance_scale = distance_scale
        self.outside_odds = (0.0 if config.outside_option_utility is None
                             else math.exp(config.outside_option_utility))

        restaurants = restaurant_repository.find_all()
        if any(r.price is None for r in restaurants):
            raise ValueError("The ranked feed needs a price on every restaurant "
                             "(delivery_sim.utils.restaurant_pricing).")
        self.max_price = max(r.price for r in restaurants)
        self.slot_weights = [config.attention_decay ** m for m in range(len(restaurants))]
        self.expected_pickups = [expected_pickup_distance(r.location, config.delivery_area_size)
                                 for r in restaurants]
        self.platform_choice = CustomerChoiceModel(
            beta=config.customer_distance_sensitivity, b=0.0, selection_stream=None,
            price_sensitivity=config.customer_price_sensitivity)

    # ----- platform value -----

    def trip_distances(self, customer_location, idle_drivers):
        """Full trip (pickup + delivery, km) per restaurant, as the platform estimates it."""
        trips = []
        for j, r in enumerate(self.restaurant_repository.find_all()):
            if idle_drivers:
                pickup = min(calculate_distance(d.location, r.location) for d in idle_drivers)
            else:
                pickup = self.expected_pickups[j]
            trips.append(pickup + calculate_distance(r.location, customer_location))
        return trips

    def closeness_scores(self, customer_location, idle_drivers):
        """C_j per restaurant, on a 0 to 100 scale."""
        return [100.0 * max(0.0, 1.0 - trip / self.distance_scale)
                for trip in self.trip_distances(customer_location, idle_drivers)]

    def platform_values(self, customer_location, idle_drivers):
        """V_j per restaurant, on a 0 to 100 scale."""
        values = []
        closeness = self.closeness_scores(customer_location, idle_drivers)
        for r, c in zip(self.restaurant_repository.find_all(), closeness):
            revenue = 100.0 * r.price / self.max_price
            values.append((1.0 - self.theta) * c + self.theta * revenue)
        return values

    # ----- what an order of the list leads to -----

    def choice_shares(self, attractions, order):
        """Choice probability of each restaurant when `order` (indices, top first) is shown."""
        odds = [0.0] * len(attractions)
        for slot, j in enumerate(order):
            odds[j] = self.slot_weights[slot] * attractions[j]
        total = sum(odds) + self.outside_odds
        return [o / total for o in odds]

    def expected_value(self, attractions, values, order):
        shares = self.choice_shares(attractions, order)
        return sum(p * v for p, v in zip(shares, values))

    # ----- orderings -----

    @staticmethod
    def _sorted_by(scores):
        # Highest score first; ties keep the restaurant order.
        return sorted(range(len(scores)), key=lambda j: -scores[j])

    def choice_aware_order(self, attractions, values):
        bar = 0.0
        order = self._sorted_by([a * (v - bar) for a, v in zip(attractions, values)])
        best = self.expected_value(attractions, values, order)
        while True:
            bar = best
            candidate = self._sorted_by([a * (v - bar) for a, v in zip(attractions, values)])
            value = self.expected_value(attractions, values, candidate)
            if value <= best + 1e-12:
                return order
            order, best = candidate, value

    def rank(self, customer_location):
        """
        Returns (display_weights, decision).
            display_weights: {restaurant_id: slot weight} for every restaurant.
            decision: record stored on the order, or on the lost customer.
        """
        restaurants = self.restaurant_repository.find_all()
        idle = self.driver_repository.find_available_drivers()
        attractions = [math.exp(u) for u in
                       self.platform_choice.utilities(customer_location, restaurants)]
        closeness = self.closeness_scores(customer_location, idle)
        values = self.platform_values(customer_location, idle)
        customer_first = self._sorted_by(attractions)

        if self.mode == 'random':
            order = [int(j) for j in self.ordering_stream.permutation(len(restaurants))]
        elif self.mode == 'customer_first':
            order = customer_first
        elif self.mode == 'greedy':
            order = self._sorted_by(values)
        else:
            order = self.choice_aware_order(attractions, values)

        shares = self.choice_shares(attractions, order)
        reference = self.choice_shares(attractions, customer_first)
        moved = sum(abs(p - r) for p, r in zip(shares, reference))
        moved += abs(sum(shares) - sum(reference))          # change in leaving

        display_weights = {restaurants[j].restaurant_id: self.slot_weights[slot]
                           for slot, j in enumerate(order)}
        decision = {
            'mode': self.mode,
            'branch': 'immediate' if idle else 'queued',
            'ranking': [restaurants[j].restaurant_id for j in order],
            'order_probability': sum(shares),
            'expected_value': sum(p * v for p, v in zip(shares, values)),
            'steering_share': moved / 2.0,                  # vs customer-first
            'values': {r.restaurant_id: v for r, v in zip(restaurants, values)},
            'closeness': {r.restaurant_id: c for r, c in zip(restaurants, closeness)},
        }
        return display_weights, decision
