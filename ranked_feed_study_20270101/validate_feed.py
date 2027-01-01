"""
Checks the feed inside the simulator against the separate offline version.

1. Every feed shown while no courier was idle is rebuilt offline and must be identical
   (with an idle courier the feed depends on courier positions, which are not stored;
   the unit tests cover that case).
2. What customers did must match the probabilities the platform predicted, within
   sampling error. z is (actual - predicted) / standard error; |z| < 3 is fine.
Run: python ranked_feed_study_20270101/validate_feed.py
"""
import os
from multiprocessing import Pool

import numpy as np

import offline
import settings as s
from delivery_sim.simulation.configuration import ExperimentConfig
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.ranked_feed_policy import expected_pickup_distance

DURATION, REPLICATIONS = 2000, 4
CASES = ([(mode, q, load, 0.0) for mode in ('random', 'customer_first') for q in s.U0
          for load in s.COURIER_INTERVALS]
         + [(mode, q, load, theta) for mode in ('greedy', 'choice_aware') for q in s.U0
            for load in s.COURIER_INTERVALS for theta in (0.0, 0.5, 1.0)])


def check(case):
    mode, q, load, theta = case
    infrastructure = s.build_infrastructure()
    restaurants = infrastructure.get_restaurant_repository().find_all()
    ids = [r.restaurant_id for r in restaurants]
    where = np.array([r.location for r in restaurants])
    price = np.array([r.price for r in restaurants])
    pickup = np.array([expected_pickup_distance(r.location, s.AREA) for r in restaurants])
    scale = 2 * infrastructure.get_analysis_results()['typical_distance']
    results = SimulationRunner(infrastructure).run_experiment(
        s.make_config(mode, q, s.COURIER_INTERVALS[load], theta),
        ExperimentConfig(DURATION, REPLICATIONS, s.MASTER_SEED))

    places, feeds, predicted, ordered = [], [], [], []
    for result in results:
        for o in result['repositories']['order'].find_all():
            places.append(o.customer_location); feeds.append(o.feed_decision)
            ordered.append(1)
        for l in result['lost_arrivals']:
            places.append(l['customer_location']); feeds.append(l['feed_decision'])
            ordered.append(0)
    predicted = np.array([f['order_probability'] for f in feeds])
    z_order = (np.sum(ordered) - predicted.sum()) / np.sqrt((predicted * (1 - predicted)).sum())

    busy = np.array([f['branch'] == 'queued' for f in feeds])
    same = None
    if mode != 'random':
        d = offline.distances(np.array(places)[busy], where)
        attraction = np.exp(-s.BETA * d - s.GAMMA * price)
        value = offline.platform_value(d + pickup, price, theta, scale)
        if mode == 'customer_first':
            expected = offline.customer_first(attraction)
        elif mode == 'greedy':
            expected = np.argsort(-value, axis=1, kind='stable')
        else:
            expected = offline.choice_aware(attraction, value, q, s.U0[q])
        shown = np.array([[ids.index(i) for i in f['ranking']] for f, b in zip(feeds, busy) if b])
        same = (shown == expected).all(1)
    return dict(case=case, n=len(feeds), busy=int(busy.sum()), same=None if same is None else int(same.sum()),
                conversion=np.mean(ordered), predicted=predicted.mean(), z=z_order)


if __name__ == '__main__':
    with Pool(4) as pool:
        rows = pool.map(check, CASES, chunksize=1)
    lines = [f"{'policy':15s} {'q':>5s} {'load':>5s} {'theta':>5s} {'customers':>9s} "
             f"{'feeds rebuilt':>15s} {'ordered':>8s} {'predicted':>9s} {'z':>6s}"]
    for r in rows:
        mode, q, load, theta = r['case']
        rebuilt = '-' if r['same'] is None else f"{r['same']}/{r['busy']}"
        lines.append(f"{mode:15s} {q:5.2f} {load:>5s} {theta:5.2f} {r['n']:9d} {rebuilt:>15s} "
                     f"{100 * r['conversion']:7.2f}% {100 * r['predicted']:8.2f}% {r['z']:+6.2f}")
    checked = [r for r in rows if r['same'] is not None]
    lines.append(f"\nFeeds identical to the offline version: {sum(r['same'] for r in checked)} of "
                 f"{sum(r['busy'] for r in checked)}. Largest |z|: {max(abs(r['z']) for r in rows):.2f}")
    print("\n".join(lines))
    with open(os.path.join(s.RESULTS, 'validation.txt'), 'w') as f:
        f.write("\n".join(lines) + "\n")
