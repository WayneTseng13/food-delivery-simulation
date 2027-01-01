"""
Greedy against choice-aware at every theta, without the simulator.

For one arriving customer choice-aware can never score below greedy, because it is the best
possible ordering. This shows how large the gap is at each theta, so the simulated sub-study
needs only one theta (settings.GREEDY_THETA). No courier is idle here (expected pickup).

Run: python ranked_feed_study_20270101/greedy_offline.py
"""
import os

import numpy as np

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
attraction = np.exp(-s.BETA * d - s.GAMMA * price)

lines = ["Per arriving customer. Share = part of choice-aware's gain in platform value that greedy reaches.",
         f"{'q':>5s} {'theta':>5s} {'feed':15s} {'orders %':>9s} {'revenue $':>10s} {'value':>7s} {'gain':>6s} {'share':>6s}"]
for q, u0 in s.U0.items():
    for theta in s.THETAS:
        v = offline.platform_value(d + pickup, price, theta, scale)
        orders = {'customer-first': offline.customer_first(attraction),
                  'greedy': np.argsort(-v, axis=1, kind='stable'),
                  'choice-aware': offline.choice_aware(attraction, v, q, u0)}
        p = {name: offline.shares(attraction, order, q, u0) for name, order in orders.items()}
        gain = {name: ((x - p['customer-first']) * v).sum(1).mean() for name, x in p.items()}
        assert (((p['choice-aware'] - p['greedy']) * v).sum(1) > -1e-9).all()
        for name, x in p.items():
            lines.append(f"{q:5.2f} {theta:5.2f} {name:15s} {100 * x.sum(1).mean():9.1f} {(x * price).sum(1).mean():10.2f} "
                         f"{(x * v).sum(1).mean():7.2f} {gain[name]:+6.2f} {100 * gain[name] / gain['choice-aware']:5.0f}%")
print("\n".join(lines))
with open(os.path.join(s.RESULTS, 'greedy_offline.txt'), 'w') as f:
    f.write("\n".join(lines) + "\n")
