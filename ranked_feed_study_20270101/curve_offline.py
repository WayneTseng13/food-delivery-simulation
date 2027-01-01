"""
How the attention curve changes the offline results. u0 is solved again for every q, so that
90% of customers order under customer-first each time. No courier is idle (expected pickup).

Run: python ranked_feed_study_20270101/curve_offline.py
"""
import os

import numpy as np
from scipy.optimize import brentq

import offline
import settings as s
from delivery_sim.utils.ranked_feed_policy import expected_pickup_distance

infrastructure = s.build_infrastructure()
restaurants = infrastructure.get_restaurant_repository().find_all()
where = np.array([r.location for r in restaurants])
price = np.array([r.price for r in restaurants])
pickup = np.array([expected_pickup_distance(r.location, s.AREA) for r in restaurants])
scale = 2 * infrastructure.get_analysis_results()['typical_distance']

customers = np.random.default_rng(5).uniform(0, s.AREA, (100000, 2))
d = offline.distances(customers, where)
trip = d + pickup
attraction = np.exp(-s.BETA * d - s.GAMMA * price)
first = offline.customer_first(attraction)

lines = ["Choice-aware against customer-first. Top/bottom: attention of slot 1 over slot 10, and the",
         "price cut that would move a customer's choice equally.",
         f"{'q':>5s} {'top/bottom':>10s} {'worth $':>8s} {'theta':>5s} {'steering %':>10s} {'orders pts':>10s} "
         f"{'revenue %':>9s} {'trip km':>8s}"]
for q in (0.95, 0.9, 0.85, 0.8, 0.75, 0.5):
    u0 = brentq(lambda u: offline.shares(attraction, first, q, u).sum(1).mean() - 0.9, -12, 0)
    base = offline.shares(attraction, first, q, u0)
    for theta in s.THETAS:
        v = offline.platform_value(trip, price, theta, scale)
        p = offline.shares(attraction, offline.choice_aware(attraction, v, q, u0), q, u0)
        moved = (np.abs(p - base).sum(1) + np.abs(p.sum(1) - base.sum(1))).mean() / 2
        revenue = (p * price).sum() / (base * price).sum() - 1
        km = (p * trip).sum() / p.sum() - (base * trip).sum() / base.sum()
        lines.append(f"{q:5.2f} {q ** -9:10.1f} {-9 * np.log(q) / s.GAMMA:8.1f} {theta:5.2f} {100 * moved:10.1f} "
                     f"{100 * (p.sum() - base.sum()) / len(d):+10.1f} {100 * revenue:+9.1f} {km:+8.2f}")
print("\n".join(lines))
with open(os.path.join(s.RESULTS, 'curve_offline.txt'), 'w') as f:
    f.write("\n".join(lines) + "\n")
