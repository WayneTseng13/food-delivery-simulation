"""
Offline version of the feed in plain numpy, written separately from
delivery_sim/utils/ranked_feed_policy.py so that the two can check each other.
Arrays have one row per customer and one column per restaurant.
"""
import numpy as np


def distances(points, restaurants):
    return np.linalg.norm(points[:, None] - restaurants[None], axis=2)


def shares(attraction, order, q, u0):
    """Choice probabilities when each row of `order` lists the restaurants top first."""
    weights = np.empty_like(attraction)
    slots = q ** np.arange(attraction.shape[1])
    np.put_along_axis(weights, order, np.broadcast_to(slots, order.shape), axis=1)
    odds = attraction * weights
    return odds / (odds.sum(1, keepdims=True) + np.exp(u0))


def customer_first(attraction):
    return np.argsort(-attraction, axis=1, kind='stable')


def choice_aware(attraction, value, q, u0):
    bar = np.zeros(len(attraction))
    for _ in range(100):
        order = np.argsort(-attraction * (value - bar[:, None]), axis=1, kind='stable')
        new = (shares(attraction, order, q, u0) * value).sum(1)
        if np.abs(new - bar).max() < 1e-11:
            return order
        bar = new
    raise RuntimeError("choice-aware ordering did not converge")


def platform_value(trip, price, theta, distance_scale):
    return ((1 - theta) * 100 * np.maximum(0, 1 - trip / distance_scale)
            + theta * 100 * price / price.max())
