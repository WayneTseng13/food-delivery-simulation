# delivery_sim/utils/customer_choice_model.py
"""
Customer restaurant choice under a distance-based random-utility (softmax) model.

The customer assigns each restaurant R a utility

    u(R) = -beta * d(R, C) + b * s(R) + eps(R)

where d(R, C) is the delivery-leg distance from R to the customer C, s(R) is 1
for the single restaurant the platform slotted (boosted) and 0 otherwise, b is
the boost strength, and eps(R) is iid Gumbel noise. Marginalizing the Gumbel
noise gives a softmax (multinomial logit) over restaurants:

    P(R) = exp(-beta*d(R,C) + b*s(R)) / sum_k exp(-beta*d(R_k,C) + b*s(R_k))

The customer samples one restaurant from P. The Gumbel noise never appears in
code -- the softmax IS the marginalized object.

Parameters
----------
beta  (>= 0, units 1/km) : proximity sensitivity.
        beta = 0     -> distance ignored; unslotted choice is uniform over all
                        restaurants (the 1/N floor).
        beta large   -> the customer almost always takes their nearest.
b     (>= 0)             : boost the slotted restaurant receives.
        b = 0        -> no steering (the slot has no effect).

Endogenous compliance
---------------------
There is no exogenous compliance constant. "Compliance" -- the chance the
customer takes the slotted restaurant -- is just P(slotted), an OUTPUT of
(beta, b, which restaurant was slotted, where the customer is). It rides beta
when the slot is near the customer and fights beta when the slot is far, so
featuring a distant restaurant self-limits.

Nesting / regression identity
-----------------------------
At beta = 0 with a slotted restaurant, the softmax mass on that restaurant is
exactly

    P(slotted) = e^b / (e^b + N - 1)

so this model reproduces the old constant-compliance-p (with uniform fallback
over the other N-1) model EXACTLY, with

    p = e^b / (e^b + N - 1)   <=>   b = ln( p*(N-1) / (1-p) ).

This is an exact identity, asserted directly in the tests, so the old constant-p
code path need not be kept alive to validate against.
"""

import math

from delivery_sim.utils.location_utils import calculate_distance


class CustomerChoiceModel:
    """
    Extensions for the feed model (Dec 2026), both off by default:

    price_sensitivity (gamma >= 0, per $): utility gets -gamma * restaurant.price.
        gamma is the NET price coefficient (price disliked minus the quality it
        buys). With gamma = 0 the price term is skipped entirely, so the
        distance-only model is reproduced bit-for-bit.

    display_weights ({restaurant_id: w > 0}): multiplies a restaurant's odds by w,
        i.e. utility gets + ln w. Used for feed position effects. Restaurants not
        in the dict get w = 1. With display_weights=None nothing is added.
        A weight of exactly 0 is allowed only together with an outside option
        or when at least one restaurant keeps a positive weight (a fully hidden
        restaurant; see assortment_policy).

    Extension for display control (Dec 2026), off by default:

    outside_utility (u0, or None): the customer may also choose NOT to order,
        an option with deterministic utility u0 (plus its own Gumbel noise).
        select() then returns None when the customer leaves. With None, every
        customer orders and the old code path runs unchanged (bit-for-bit).
    """

    def __init__(self, beta, b, selection_stream, price_sensitivity=0.0, outside_utility=None):
        if beta < 0:
            raise ValueError(f"beta (distance sensitivity) must be >= 0, got {beta}.")
        if b < 0:
            raise ValueError(f"b (recommendation boost) must be >= 0, got {b}.")
        if price_sensitivity < 0:
            raise ValueError(f"price_sensitivity (gamma) must be >= 0, got {price_sensitivity}.")
        self.beta = beta
        self.b = b
        self.selection_stream = selection_stream
        self.price_sensitivity = price_sensitivity
        self.outside_utility = outside_utility

    def utilities(self, customer_location, restaurants, boost_id=None, display_weights=None):
        """Deterministic utilities, aligned to `restaurants`. Consumes no randomness."""
        utilities = []
        for r in restaurants:
            u = -self.beta * calculate_distance(r.location, customer_location)
            if self.price_sensitivity != 0.0:
                if r.price is None:
                    raise ValueError(
                        f"price_sensitivity={self.price_sensitivity} but restaurant "
                        f"{r.restaurant_id} has no price. Assign prices first "
                        f"(delivery_sim.utils.restaurant_pricing).")
                u -= self.price_sensitivity * r.price
            if boost_id is not None and r.restaurant_id == boost_id:
                u += self.b
            if display_weights is not None:
                w = display_weights.get(r.restaurant_id, 1.0)
                if w < 0:
                    raise ValueError(f"display weight must be >= 0, got {w}")
                if w == 0.0:
                    u = float('-inf')        # fully hidden: cannot be chosen
                elif w != 1.0:
                    u += math.log(w)
            utilities.append(u)
        return utilities

    def choice_probabilities(self, customer_location, restaurants, boost_id, display_weights=None):
        """
        Softmax probability vector over `restaurants`, aligned to their order.

        boost_id is the restaurant_id of the slotted restaurant (b applied), or
        None when nothing is slotted (Policy U). display_weights optionally
        multiplies restaurants' odds (feed positions). Pure function of its
        arguments: consumes no randomness, so it is safe to call for offline
        calibration and diagnostics without perturbing any RNG stream.
        """
        # Linear utilities. Numerically stabilized by subtracting the max before
        # exponentiating (shifts cancel in the normalization).
        utilities = self.utilities(customer_location, restaurants, boost_id, display_weights)

        u_max = max(utilities)
        weights = [math.exp(u - u_max) for u in utilities]
        total = sum(weights)
        return [w / total for w in weights]

    def choice_probabilities_with_outside(self, customer_location, restaurants, boost_id=None,
                                          display_weights=None):
        """
        (probabilities over `restaurants`, probability of not ordering). Requires
        outside_utility to be set. Pure function; consumes no randomness.
        """
        if self.outside_utility is None:
            raise ValueError("choice_probabilities_with_outside requires outside_utility.")
        utilities = self.utilities(customer_location, restaurants, boost_id, display_weights)
        u0 = self.outside_utility
        u_max = max(max(utilities), u0)
        weights = [math.exp(u - u_max) for u in utilities]
        w0 = math.exp(u0 - u_max)
        total = sum(weights) + w0
        return [w / total for w in weights], w0 / total

    def select(self, customer_location, restaurants, boost_id, display_weights=None):
        """
        Sample one restaurant from the softmax, consuming exactly one draw from
        the selection stream. Returns the chosen Restaurant.

        This single draw replaces BOTH the old uniform restaurant draw (U) and
        the old compliance-coin-plus-uniform-fallback (curated). One arrival ->
        one draw on the selection stream, every policy (feed policies included).
        """
        if self.outside_utility is not None:
            # One draw over the restaurants plus the outside option (last index).
            # Returns None when the customer leaves without ordering.
            probs, p0 = self.choice_probabilities_with_outside(
                customer_location, restaurants, boost_id, display_weights)
            idx = self.selection_stream.choice(len(restaurants) + 1, p=probs + [p0])
            return None if idx == len(restaurants) else restaurants[idx]
        probs = self.choice_probabilities(customer_location, restaurants, boost_id,
                                          display_weights)
        idx = self.selection_stream.choice(len(restaurants), p=probs)
        return restaurants[idx]