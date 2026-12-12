"""
Offline calibration and preliminary analysis for the display-control study.

Choice level only: what ONE arriving customer does, averaged over a 100 x 100 grid
of customer locations. No queues, no drivers: the fleet cost of an order is its
delivery leg (restaurant -> customer), which is exactly the platform's cost
signal whenever no driver is idle.

Steps
  1. u0 (utility of not ordering) for conversion targets 80 / 90 / 95 % when every
     restaurant is shown.
  2. Lever comparison (RQ1): how much each display lever moves choices.
       ordering    the Dec 10 feed (customer's top 4, weights 2/1.5/1.25/1.125):
                   customer-first, fleet-best and revenue-best orders (all 24 checked)
       radius      show restaurants within r km (at least the nearest)
       value       show the value-ordered set maximizing price - rho * leg
     for epsilon (hidden visibility) 0 / 0.1 / 0.3 and the three conversion targets.
  3. Offline frontiers used to choose the simulation grids for r and rho.

Writes results/display_calibration.json.   Run: python display_calibration.py
"""
import os
import json
import itertools

import numpy as np

from display_common import (AREA, NUM_RESTAURANTS, DRIVER_SPEED, STRUCTURAL_SEED, PRICE_LOW,
                            PRICE_HIGH, PRICE_SEED, BETA, GAMMA, POSITION_WEIGHTS,
                            CONVERSION_TARGET, EPSILON, CALIBRATION_FILE, RESULTS, quiet_logging)
from delivery_sim.simulation.configuration import StructuralConfig
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices

G = 100
TARGETS = [0.80, 0.90, 0.95]
EPSILONS = [0.0, 0.1, 0.3]
RADII = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 15.0]
RHOS = [0.0, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0]


def setup():
    quiet_logging()
    infra = Infrastructure(StructuralConfig(AREA, NUM_RESTAURANTS, DRIVER_SPEED), STRUCTURAL_SEED)
    repo = infra.get_restaurant_repository()
    assign_evenly_spaced_prices(repo, PRICE_LOW, PRICE_HIGH, PRICE_SEED)
    rest = repo.find_all()
    R = np.array([r.location for r in rest])
    p = np.array([r.price for r in rest])
    c = (np.arange(G) + 0.5) * AREA / G
    gx, gy = np.meshgrid(c, c)
    C = np.column_stack([gx.ravel(), gy.ravel()])
    D = np.linalg.norm(C[:, None, :] - R[None, :, :], axis=2)
    return R, p, C, D


def welfare(E, e0, W, P):
    with np.errstate(divide='ignore'):
        lnW = np.where(W > 0, np.log(np.where(W > 0, W, 1.0)), 0.0)
    logsum = np.log((E * W).sum(1) + e0)
    return ((logsum - (P * lnW).sum(1)) / BETA).mean()


def outcome(E, e0, W, D, p, base=None):
    """Mean outcomes for customers with attractiveness E (n x N), display weights W."""
    X = E * W
    den = X.sum(1) + e0
    P = X / den[:, None]
    conv = P.sum(1)
    out = dict(conversion=conv.mean(),
               leg_per_order=(P * D).sum(1).sum() / conv.sum(),
               price_per_order=(P * p).sum(1).sum() / conv.sum(),
               revenue_per_arrival=(P * p).sum(1).mean(),
               fleet_km_per_arrival=(P * D).sum(1).mean(),
               # expected TRUE utility per arrival (km-equivalents): logsum of display-adjusted
               # utilities minus E[ln w of the chosen option]; see display_common.expected_welfare_km
               cust_util_km=welfare(E, e0, W, P))
    if base is not None:
        P0, c0 = base
        # share of arriving customers whose choice the display moves (total variation,
        # outside option included), relative to showing everything
        out['moved_share'] = 0.5 * (np.abs(P - P0).sum(1) + np.abs((1 - conv) - (1 - c0))).mean()
    return out, P, conv


def solve_u0(E, target):
    lo, hi = -20.0, 20.0
    for _ in range(100):
        mid = (lo + hi) / 2
        conv = (E.sum(1) / (E.sum(1) + np.exp(mid))).mean()
        lo, hi = (mid, hi) if conv > target else (lo, mid)
    return (lo + hi) / 2


def ordering_weights(E, D, p, mode):
    n, N = E.shape
    M = len(POSITION_WEIGHTS)
    cand = np.argsort(-E, axis=1, kind='stable')[:, :M]
    W = np.ones((n, N))
    if mode == 'customer_first':
        for m in range(M):
            W[np.arange(n), cand[:, m]] = POSITION_WEIGHTS[m]
        return W
    if mode == 'random':
        return None     # handled by random_order_outcome (average over all M! orders)
    # best of all M! orders for the given per-order value (fleet: -leg, revenue: price)
    val = -D if mode == 'fleet' else np.broadcast_to(p, D.shape)
    best = None
    for perm in itertools.permutations(range(M)):
        Wp = np.ones((n, N))
        for m, ci in enumerate(perm):
            Wp[np.arange(n), cand[:, ci]] = POSITION_WEIGHTS[m]
        X = E * Wp
        v = (X * val).sum(1) / X.sum(1)
        if best is None:
            best, bestW = v, Wp
        else:
            better = v > best + 1e-12
            best = np.where(better, v, best)
            bestW[better] = Wp[better]
    return bestW


def random_order_outcome(E, e0, D, p, base):
    """Expected outcomes of a uniformly random order of the top-M candidates."""
    n, N = E.shape
    M = len(POSITION_WEIGHTS)
    cand = np.argsort(-E, axis=1, kind='stable')[:, :M]
    Ps, Ws = [], []
    for perm in itertools.permutations(range(M)):
        W = np.ones((n, N))
        for m, ci in enumerate(perm):
            W[np.arange(n), cand[:, ci]] = POSITION_WEIGHTS[m]
        X = E * W
        Ps.append(X / (X.sum(1) + e0)[:, None])
        Ws.append(W)
    P = np.mean(Ps, axis=0)
    conv = P.sum(1)
    P0, c0 = base
    return dict(conversion=conv.mean(),
                leg_per_order=(P * D).sum(1).sum() / conv.sum(),
                price_per_order=(P * p).sum(1).sum() / conv.sum(),
                revenue_per_arrival=(P * p).sum(1).mean(),
                fleet_km_per_arrival=(P * D).sum(1).mean(),
                cust_util_km=float(np.mean([welfare(E, e0, Wp, Pp) for Wp, Pp in zip(Ws, Ps)])),
                moved_share=0.5 * (np.abs(P - P0).sum(1) + np.abs((1 - conv) - (1 - c0))).mean()), P, conv


def radius_weights(D, r, eps):
    W = np.where(D <= r, 1.0, eps)
    W[np.arange(len(D)), D.argmin(1)] = 1.0
    return W


def value_weights(E, e0, D, p, rho, eps):
    n, N = E.shape
    V = p[None, :] - rho * D
    order = np.argsort(-V, axis=1)
    Es = np.take_along_axis(E, order, 1)
    Vs = np.take_along_axis(V, order, 1)
    num = eps * (E * V).sum(1)[:, None] + (1 - eps) * np.cumsum(Es * Vs, 1)
    den = eps * E.sum(1)[:, None] + (1 - eps) * np.cumsum(Es, 1) + e0
    k = (num / den).argmax(1) + 1
    W = np.full((n, N), eps)
    for i in range(n):
        W[i, order[i, :k[i]]] = 1.0
    return W, k


def main():
    R, p, C, D = setup()
    E = np.exp(-BETA * D - GAMMA * p)
    res = {'beta': BETA, 'gamma': GAMMA, 'u0': {}, 'levers': {}, 'radius': {}, 'value': {}}
    print(f"beta={BETA:.4f} gamma={GAMMA:.4f}")
    print(f"mean delivery leg, nearest restaurant: {D.min(1).mean():.2f} km; uniform choice: {D.mean():.2f} km")
    for t in TARGETS:
        res['u0'][str(t)] = solve_u0(E, t)
    print("u0:", {k: round(v, 3) for k, v in res['u0'].items()})

    for t in TARGETS:
        u0 = res['u0'][str(t)]
        e0 = np.exp(u0)
        full, P0, c0 = outcome(E, e0, np.ones_like(E), D, p)
        for eps in EPSILONS:
            key = f"conv{t}_eps{eps}"
            rows = {'full': full}
            # orderings: 'moved' is measured against a RANDOM order of the same feed,
            # because any feed raises total attractiveness (all position weights >= 1)
            rows['order_random'], Pr, cr = random_order_outcome(E, e0, D, p, (P0, c0))
            for mode in ('customer_first', 'fleet', 'revenue'):
                rows['order_' + mode], _, _ = outcome(E, e0, ordering_weights(E, D, p, mode), D, p, (Pr, cr))
            for r in RADII:
                o, _, _ = outcome(E, e0, radius_weights(D, r, eps), D, p, (P0, c0))
                o['num_shown'] = float(radius_weights(D, r, 0.0).sum(1).mean())
                rows[f'radius_{r}'] = o
            for rho in RHOS:
                W, k = value_weights(E, e0, D, p, rho, eps)
                o, _, _ = outcome(E, e0, W, D, p, (P0, c0))
                o['num_shown'] = float(k.mean())
                rows[f'value_{rho}'] = o
            res['levers'][key] = rows

    # print the central case and the epsilon / walk-away sensitivity of key rows
    def show(key):
        print(f"\n== {key}")
        print(f"{'display':22s} {'conv':>6s} {'moved':>6s} {'leg/ord':>7s} {'km/arr':>7s} {'$/ord':>6s} "
              f"{'$/arr':>6s} {'util':>6s} {'shown':>5s}")
        for name, o in res['levers'][key].items():
            print(f"{name:22s} {o['conversion']:6.3f} {o.get('moved_share', 0):6.3f} {o['leg_per_order']:7.2f} "
                  f"{o['fleet_km_per_arrival']:7.2f} {o['price_per_order']:6.2f} {o['revenue_per_arrival']:6.2f} "
                  f"{o['cust_util_km']:6.2f} {o.get('num_shown', 10):5.1f}")
    show(f"conv{CONVERSION_TARGET}_eps{EPSILON}")
    for t in TARGETS:
        for eps in EPSILONS:
            if (t, eps) != (CONVERSION_TARGET, EPSILON):
                show(f"conv{t}_eps{eps}")
    os.makedirs(RESULTS, exist_ok=True)
    with open(CALIBRATION_FILE, 'w') as f:
        json.dump(res, f, indent=1)
    print(f"\nwrote {CALIBRATION_FILE}")


if __name__ == '__main__':
    main()
