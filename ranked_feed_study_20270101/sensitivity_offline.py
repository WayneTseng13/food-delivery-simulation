"""
Offline screen for the sensitivity study: which assumptions could change the main patterns?

One assumption is changed at a time, u0 is solved again so that 90% order under customer-first
(unless that share is what changes), and choice-aware is compared with customer-first.
Trips are the platform's estimates; waiting and delivery time need the simulator.
'idle': three couriers idle at random places; 'none': no courier idle (expected pickup).

Run: python ranked_feed_study_20270101/sensitivity_offline.py
"""
import os
from multiprocessing import Pool

import numpy as np
from scipy.optimize import brentq

import offline
import settings as s
from delivery_sim.utils.ranked_feed_policy import expected_pickup_distance

restaurants = s.build_infrastructure().get_restaurant_repository().find_all()
WHERE = np.array([r.location for r in restaurants])
PRICE = np.array([r.price for r in restaurants])
PICKUP = np.array([expected_pickup_distance(r.location, s.AREA) for r in restaurants])
BASE = dict(where=WHERE, price=PRICE, area=s.AREA, q=s.MAIN_Q, beta=s.BETA, gamma=s.GAMMA,
            conversion=0.9, scale=None, believed_beta=None, customers=40000, seed=11)


def by_location(central):
    # the same ten prices, dearest at the most central (or most remote) restaurant
    price = np.empty(len(PRICE))
    price[np.argsort(PICKUP if central else -PICKUP)] = np.sort(PRICE)[::-1]
    return price


def screen(changes):
    x = {**BASE, **changes}
    rng = np.random.default_rng(x['seed'])
    customers = rng.uniform(0, x['area'], (x['customers'], 2))
    d = offline.distances(customers, x['where'])
    pickup = np.array([expected_pickup_distance(w, x['area']) for w in x['where']])
    idle = np.min([offline.distances(rng.uniform(0, x['area'], (len(d), 2)), x['where']) for _ in range(3)], axis=0)
    scale = x['scale'] or 4 * pickup.mean()                 # 2 x typical trip
    true = np.exp(-x['beta'] * d - x['gamma'] * x['price'])
    believed = true if x['believed_beta'] is None else np.exp(-x['believed_beta'] * d - x['gamma'] * x['price'])
    best = offline.customer_first(true)
    u0 = brentq(lambda u: offline.shares(true, best, x['q'], u).sum(1).mean() - x['conversion'], -25, 5)
    base = offline.shares(true, offline.customer_first(believed), x['q'], u0)
    out = {}
    for state, trip in (('none', d + pickup), ('idle', d + idle)):
        for theta in s.THETAS:
            value = offline.platform_value(trip, x['price'], theta, scale)
            p = offline.shares(true, offline.choice_aware(believed, value, x['q'], u0), x['q'], u0)
            out[state, theta] = (100 * ((p * x['price']).sum() / (base * x['price']).sum() - 1),
                                 100 * (p.sum() - base.sum()) / len(d),
                                 (p * trip).sum() / p.sum() - (base * trip).sum() / base.sum())
    return out


def random_map(seed):
    rng = np.random.default_rng(1000 + seed)
    return dict(where=rng.uniform(0, 10, (10, 2)), price=rng.permutation(PRICE), customers=6000, seed=seed)


def more_restaurants(n, seed=7):
    rng = np.random.default_rng(seed)
    return dict(where=rng.uniform(0, 10, (n, 2)), price=rng.permutation(np.linspace(10, 30, n)))


CASES = [
    ('Main study', {}),
    ('Attention: flatter, q 0.9', dict(q=0.9)),
    ('Attention: steeper, q 0.75', dict(q=0.75)),
    ('Distance matters less, 20% nearest', dict(beta='20%')),
    ('Distance matters more, 40% nearest', dict(beta='40%')),
    ('Price matters less, 60% at $10', dict(gamma=np.log(0.6 / 0.4) / 10)),
    ('Price matters more, 80% at $10', dict(gamma=np.log(0.8 / 0.2) / 10)),
    ('Customers leave more easily, 80% order', dict(conversion=0.8)),
    ('Customers leave less easily, 95% order', dict(conversion=0.95)),
    ('Narrow prices, $15 to $25', dict(price=15 + (PRICE - 10) / 2)),
    ('Wide prices, $5 to $35', dict(price=5 + (PRICE - 10) * 1.5)),
    ('Expensive restaurants central', dict(price=by_location(True))),
    ('Expensive restaurants remote', dict(price=by_location(False))),
    ('Small city, 5 km', dict(where=WHERE / 2, area=5.0)),
    ('Large city, 15 km', dict(where=WHERE * 1.5, area=15.0)),
    ('5 restaurants', more_restaurants(5)),
    ('20 restaurants', more_restaurants(20)),
    ('Shorter distance scale, 16.2 km', dict(scale=16.2)),
    ('Platform underrates distance, beta 0.2', dict(believed_beta=0.2)),
    ('Platform overrates distance, beta 0.6', dict(believed_beta=0.6)),
    ('Easy to steer: q 0.75, 20% nearest, 95%', dict(q=0.75, beta='20%', conversion=0.95)),
    ('Hard to steer: q 0.9, 40% nearest, 80%', dict(q=0.9, beta='40%', conversion=0.8)),
]


def beta_for_nearest(share):
    d = offline.distances(np.random.default_rng(3).uniform(0, 10, (100000, 2)), WHERE)
    near = d.argmin(1)

    def nearest(beta):
        a = np.exp(-beta * d - s.GAMMA * PRICE)
        return (a[np.arange(len(d)), near] / a.sum(1)).mean()
    return brentq(lambda b: nearest(b) - share, 0.01, 3)


if __name__ == '__main__':
    betas = {'20%': beta_for_nearest(0.2), '40%': beta_for_nearest(0.4)}
    cases = [(name, {k: betas.get(v, v) if k == 'beta' else v for k, v in c.items()}) for name, c in CASES]
    with Pool(4) as pool:
        out = pool.map(screen, [c for _, c in cases], chunksize=1)
        maps = pool.map(screen, [random_map(i) for i in range(200)], chunksize=5)
    lines = [f'beta: 20% nearest = {betas["20%"]:.3f}, 40% nearest = {betas["40%"]:.3f}', '',
             'Choice-aware minus customer-first. rev = revenue %, ord = customers who order (points), trip = km per order',
             f'{"":42s} {"theta 0.25":^31s}   {"theta 1":^31s}   {"gain by":>7s}',
             f'{"":42s} {"rev":>6s} {"ord":>6s} {"trip none":>9s} {"trip idle":>9s}  '
             f'{"rev":>6s} {"ord":>6s} {"trip none":>9s} {"trip idle":>9s}  {"0.75":>6s}']

    def row(name, r):
        cells = [f'{r["none", t][0]:+6.1f} {r["none", t][1]:+6.1f} {r["none", t][2]:+9.2f} {r["idle", t][2]:+9.2f} '
                 for t in (0.25, 1.0)]
        return f'{name:42s} ' + ' '.join(cells) + f' {100 * r["none", 0.75][0] / r["none", 1.0][0]:5.0f}%'
    lines += [row(name, r) for (name, _), r in zip(cases, out)]

    def share(test):
        return 100 * np.mean([test(r) for r in maps])
    lines += ['', '200 random maps (new restaurant places, prices shuffled): share of maps where',
              f'  theta 0.25 raises revenue and shortens trips, no courier idle: '
              f'{share(lambda r: r["none", .25][0] > 0 and r["none", .25][2] < 0):.0f}%',
              f'  the same with couriers idle: {share(lambda r: r["idle", .25][0] > 0 and r["idle", .25][2] < 0):.0f}%',
              f'  the same at theta 0.5, no courier idle / idle: '
              f'{share(lambda r: r["none", .5][0] > 0 and r["none", .5][2] < 0):.0f}% / '
              f'{share(lambda r: r["idle", .5][0] > 0 and r["idle", .5][2] < 0):.0f}%',
              f'  theta 1 lengthens trips, no courier idle / idle: {share(lambda r: r["none", 1.][2] > 0):.0f}% / '
              f'{share(lambda r: r["idle", 1.][2] > 0):.0f}%',
              f'  theta 0.75 already gives 90% of the revenue gain: '
              f'{share(lambda r: r["none", .75][0] > 0.9 * r["none", 1.][0]):.0f}%']
    for label, i in (('revenue %', 0), ('orders, points', 1), ('trip km', 2)):
        for t in (0.25, 1.0):
            low, mid, high = np.percentile([r['none', t][i] for r in maps], [5, 50, 95])
            lines.append(f'  {label} at theta {t}: median {mid:+.2f}, 90% of maps between {low:+.2f} and {high:+.2f}')
    print('\n'.join(lines))
    with open(os.path.join(s.RESULTS, 'sensitivity_offline.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
