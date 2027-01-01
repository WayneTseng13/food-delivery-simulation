"""
Checks that the settled customer values reproduce the stated behaviours, and solves u0.
Run: python ranked_feed_study_20270101/calibrate.py
"""
import os

import numpy as np
from scipy.optimize import brentq

import offline
import settings as s

infrastructure = s.build_infrastructure()
restaurants = infrastructure.get_restaurant_repository().find_all()
where = np.array([r.location for r in restaurants])
price = np.array([r.price for r in restaurants])

customers = np.random.default_rng(3).uniform(0, s.AREA, (400000, 2))
d = offline.distances(customers, where)
attraction = np.exp(-s.BETA * d - s.GAMMA * price)
rows, nearest = np.arange(len(d)), d.argmin(1)

lines = ["Behaviour the settled values produce",
         f"  $10 cheaper, same distance:   {100 / (1 + np.exp(-10 * s.GAMMA)):.1f}% pick it (target 70%)",
         f"  1 km closer, same price:      {100 / (1 + np.exp(-s.BETA)):.1f}% pick it",
         f"  choose their nearest (all equally visible): "
         f"{100 * (attraction / attraction.sum(1, keepdims=True))[rows, nearest].mean():.1f}% (target 30%)",
         f"  1 km is worth ${s.BETA / s.GAMMA:.2f}", "",
         "u0 for 90% ordering under customer-first"]
order = offline.customer_first(attraction)
for q in s.U0:
    u0 = brentq(lambda u: offline.shares(attraction, order, q, u).sum(1).mean() - 0.9, -10, 0)
    p = offline.shares(attraction, order, q, s.U0[q])
    lines.append(f"  q = {q}: solved {u0:.3f}, used {s.U0[q]}, ordering {100 * p.sum(1).mean():.2f}%, "
                 f"nearest {100 * p[rows, nearest].sum() / p.sum():.1f}% of orders")
typical = infrastructure.get_analysis_results()['typical_distance']
lines += ["", f"Distance scale: 2 x typical trip {typical:.3f} km = {2 * typical:.2f} km"]
print("\n".join(lines))
with open(os.path.join(s.RESULTS, 'calibration.txt'), 'w') as f:
    f.write("\n".join(lines) + "\n")
