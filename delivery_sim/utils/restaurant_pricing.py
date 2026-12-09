"""
Restaurant prices for the price-aware choice model.

Prices are evenly spaced between price_low and price_high, one value per
restaurant, and assigned to restaurants by a permutation drawn from a DEDICATED
generator seeded with price_seed. Only the assignment of prices to locations is
random; the spread of prices is fixed. The structural (location) stream is never
touched, so the seed-42 layout is unchanged.

Usage:
    assign_evenly_spaced_prices(infrastructure.get_restaurant_repository(),
                                price_low=10.0, price_high=30.0, price_seed=1)
"""

import numpy as np


def evenly_spaced_prices(num_restaurants, price_low, price_high, price_seed):
    """Return the list of prices in restaurant order (R1, R2, ...)."""
    if num_restaurants < 1:
        raise ValueError("num_restaurants must be >= 1")
    if price_high < price_low:
        raise ValueError("price_high must be >= price_low")
    levels = np.linspace(price_low, price_high, num_restaurants)
    rng = np.random.default_rng(price_seed)
    return [float(x) for x in levels[rng.permutation(num_restaurants)]]


def assign_evenly_spaced_prices(restaurant_repository, price_low, price_high, price_seed):
    """Set restaurant.price on every restaurant in the repository. Returns {id: price}."""
    restaurants = restaurant_repository.find_all()
    prices = evenly_spaced_prices(len(restaurants), price_low, price_high, price_seed)
    for r, price in zip(restaurants, prices):
        r.price = price
    return {r.restaurant_id: r.price for r in restaurants}
