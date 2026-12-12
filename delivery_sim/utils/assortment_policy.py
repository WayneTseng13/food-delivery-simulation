"""
Assortment control: the platform decides WHICH restaurants each arriving customer
is shown (Dec 2026).

Display model
-------------
Every restaurant is either shown or hidden. A shown restaurant keeps its normal
choice odds (display weight 1). A hidden restaurant's odds are multiplied by the
hidden visibility epsilon (0 <= epsilon <= 1): customers can still find it by
searching, but much less often. epsilon = 0 means hidden restaurants cannot be
chosen at all; epsilon = 1 means hiding has no effect. Nothing is ordered within
the shown set (all shown restaurants get the same weight), so this lever is kept
separate from feed ordering (FeedPolicy).

Policies (mode)
---------------
    'radius'  Show every restaurant within `radius` km of the customer, and
              always at least the nearest one. This is the rule platforms use in
              practice (a delivery radius). It reads only distances.

    'value'   Show the set of restaurants that maximizes the platform's expected
              value of this arrival,

                  V(S) = sum_j P_j(S) * v_j,    v_j = price_j - rho * c_j,

              where P_j(S) is the customer's choice probability given the shown
              set (including the chance of not ordering, worth 0), c_j is the
              fleet km of serving the order from j (same as FeedPolicy.fleet_cost:
              nearest idle driver -> j -> customer if a driver is idle, otherwise
              j -> customer), and rho is the dollars of order value the platform
              would give up to save one km of courier travel.
                  rho = 0      pure revenue (show what earns most)
                  rho large    mostly operational (show what is cheap to serve)

              Exact optimum, by a classic result for logit choice (Talluri and van
              Ryzin, 2004): the best set is "value-ordered" -- every restaurant
              whose v_j is above some threshold. Adding restaurant j raises V
              exactly when v_j > V, which holds with hidden visibility epsilon > 0
              too. So the policy sorts by v_j and checks the N nested sets. At
              least one restaurant is always shown. (Degenerate case: if even the
              best restaurant is worth less than showing nothing -- every order
              costs more fleet km than it earns at this rho -- the true optimum
              would be to show nothing or a restaurant nobody wants; the policy
              then shows the single best-valued restaurant instead. This only
              happens at very large rho.)

              The platform's model of the customer is the TRUE choice model (same
              beta, gamma, outside utility, epsilon): a best case.

Neither policy consumes randomness.
"""

from delivery_sim.utils.location_utils import calculate_distance
from delivery_sim.utils.customer_choice_model import CustomerChoiceModel
from delivery_sim.utils.feed_policy import fleet_cost


class AssortmentPolicy:

    VALID_MODES = ('radius', 'value')

    def __init__(self, restaurant_repository, driver_repository, config):
        self.restaurant_repository = restaurant_repository
        self.driver_repository = driver_repository
        self.mode = config.assortment_policy
        if self.mode not in self.VALID_MODES:
            raise ValueError(f"assortment_policy must be one of {self.VALID_MODES}, got {self.mode!r}")
        self.epsilon = config.hidden_visibility
        self.radius = config.assortment_radius
        self.rho = config.assortment_fleet_price
        self.platform_choice = CustomerChoiceModel(
            beta=config.customer_distance_sensitivity, b=0.0, selection_stream=None,
            price_sensitivity=config.customer_price_sensitivity,
            outside_utility=config.outside_option_utility)

    def _weights(self, restaurants, shown_ids):
        return {r.restaurant_id: (1.0 if r.restaurant_id in shown_ids else self.epsilon)
                for r in restaurants}

    def _expected_value(self, customer_location, restaurants, shown_ids, values):
        w = self._weights(restaurants, shown_ids)
        if self.platform_choice.outside_utility is None:
            probs = self.platform_choice.choice_probabilities(customer_location, restaurants, None, w)
        else:
            probs, _ = self.platform_choice.choice_probabilities_with_outside(
                customer_location, restaurants, None, w)
        return sum(p * v for p, v in zip(probs, values))

    def show(self, customer_location):
        """
        Returns (display_weights, decision).
            display_weights: {restaurant_id: 1 if shown else epsilon}, every restaurant.
            decision: diagnostics stamped on the order (or on the lost arrival).
        """
        restaurants = self.restaurant_repository.find_all()
        dists = [calculate_distance(r.location, customer_location) for r in restaurants]
        idle = self.driver_repository.find_available_drivers()
        branch = 'immediate' if idle else 'queued'
        nearest = min(range(len(restaurants)), key=lambda j: dists[j])

        if self.mode == 'radius':
            shown = {restaurants[j].restaurant_id for j in range(len(restaurants))
                     if dists[j] <= self.radius}
            shown.add(restaurants[nearest].restaurant_id)
            expected_value = None
        else:
            values = [(r.price if r.price is not None else 0.0)
                      - self.rho * fleet_cost(r, customer_location, idle) for r in restaurants]
            order = sorted(range(len(restaurants)), key=lambda j: -values[j])
            best_set = None
            best_val = None
            for k in range(1, len(restaurants) + 1):
                ids = {restaurants[j].restaurant_id for j in order[:k]}
                val = self._expected_value(customer_location, restaurants, ids, values)
                if best_val is None or val > best_val + 1e-12:
                    best_val = val
                    best_set = ids
            shown = best_set
            expected_value = best_val

        decision = {
            'mode': self.mode,
            'branch': branch,
            'shown': sorted(shown),
            'num_shown': len(shown),
            'nearest_shown': restaurants[nearest].restaurant_id in shown,
            'expected_value': expected_value,
        }
        return self._weights(restaurants, shown), decision
