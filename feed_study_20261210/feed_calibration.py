"""
Offline calibration for the minimal feed-curation study.

Choice-level only: expected outcomes of ONE order, averaged over a 200 x 200 grid
of customer locations (no queues, no dynamics).

Steps
  1. Layout + prices: the seed-42 restaurants with evenly spaced prices.
  2. beta such that P(order from nearest) = 40% with no display effects.
  3. Sanity checks under three displays (none / random feed / customer-first feed):
     P(nearest), demand shares, average price paid, mean delivery leg.
  4. Offline per-order frontier of greedy and choice-aware feeds over a lambda grid
     (queued case: fleet km = delivery leg; idle case: + nearest of 3 random idle
     drivers), used to choose the lambda values for the simulation.
  5. Write results/calibration_results.json (study scripts read beta and lambdas
     from it; Gate references for the simulation check come from it too).

Run:  python feed_calibration.py
"""
import os
import json
import itertools
import numpy as np

from feed_common import (AREA, NUM_RESTAURANTS, DRIVER_SPEED, STRUCTURAL_SEED, PRICE_LOW,
                         PRICE_HIGH, PRICE_SEED, P_NEAREST_TARGET, GAMMA, POSITION_WEIGHTS,
                         CALIBRATION_FILE, HERE)
from delivery_sim.simulation.configuration import StructuralConfig
from delivery_sim.infrastructure.infrastructure import Infrastructure
from delivery_sim.utils.restaurant_pricing import assign_evenly_spaced_prices
from delivery_sim.utils.logging_system import configure_logging
from delivery_sim.simulation.configuration import LoggingConfig

configure_logging(LoggingConfig(console_level="ERROR"))

G = 200
M = len(POSITION_WEIGHTS)
PERMS = np.array(list(itertools.permutations(range(M))))


def softmax(u):
    u = u - u.max(1, keepdims=True)
    w = np.exp(u)
    return w / w.sum(1, keepdims=True)


def setup():
    infra = Infrastructure(StructuralConfig(AREA, NUM_RESTAURANTS, DRIVER_SPEED), STRUCTURAL_SEED)
    repo = infra.get_restaurant_repository()
    prices = assign_evenly_spaced_prices(repo, PRICE_LOW, PRICE_HIGH, PRICE_SEED)
    rest = repo.find_all()
    R = np.array([r.location for r in rest])
    p = np.array([r.price for r in rest])
    ids = [r.restaurant_id for r in rest]
    c = (np.arange(G) + 0.5) * AREA / G
    gx, gy = np.meshgrid(c, c)
    C = np.column_stack([gx.ravel(), gy.ravel()])
    D = np.linalg.norm(C[:, None, :] - R[None, :, :], axis=2)
    return ids, R, p, C, D


def calibrate_beta(D, p, target):
    near = D.argmin(1)
    idx = np.arange(len(D))
    lo, hi = 0.0, 20.0
    for _ in range(60):
        m = 0.5 * (lo + hi)
        P = softmax(-m * D - GAMMA * p[None, :])
        if P[idx, near].mean() < target:
            lo = m
        else:
            hi = m
    return 0.5 * (lo + hi)


def feed_weights(cand, order):
    """cand: S x M candidate ids (most likely first); order: S x M permutation (top first).
    Returns S x N display weights."""
    S = cand.shape[0]
    W = np.ones((S, NUM_RESTAURANTS))
    placed = np.take_along_axis(cand, order, 1)
    for m, w in enumerate(POSITION_WEIGHTS):
        W[np.arange(S), placed[:, m]] = w
    return W


def display_probs(E, W):
    x = E * W
    return x / x.sum(1, keepdims=True)


def outcomes(P, p, D, c):
    return dict(revenue=float((P @ p).mean()), leg_km=float((P * D).sum(1).mean()),
                fleet_km=float((P * c).sum(1).mean()))


def main():
    ids, R, p, C, D = setup()
    S = len(C)
    idx = np.arange(S)
    near = D.argmin(1)
    out = {'gamma': GAMMA, 'position_weights': list(POSITION_WEIGHTS),
           'prices': dict(zip(ids, p.tolist()))}

    # ---- 1. layout and prices
    catchment = np.bincount(near, minlength=NUM_RESTAURANTS) / S
    mean_dist = D.mean(0)
    print("Restaurant  location        price  catchment  mean dist")
    for i, rid in enumerate(ids):
        print(f"{rid:>5}   ({R[i,0]:4.1f}, {R[i,1]:4.1f})   ${p[i]:5.2f}   {catchment[i]:.3f}     {mean_dist[i]:.2f}")
    out['corr_price_catchment'] = float(np.corrcoef(p, catchment)[0, 1])
    out['corr_price_meandist'] = float(np.corrcoef(p, mean_dist)[0, 1])
    print(f"corr(price, catchment) = {out['corr_price_catchment']:+.2f}, "
          f"corr(price, mean distance) = {out['corr_price_meandist']:+.2f}")

    # ---- 2. beta
    beta = calibrate_beta(D, p, P_NEAREST_TARGET)
    out['beta'] = beta
    print(f"\ngamma = {GAMMA:.4f} per $ ; beta = {beta:.4f} per km  ($10 of price = {10*GAMMA/beta:.2f} km of distance)")

    E = np.exp(-beta * D - GAMMA * p[None, :])
    E = E / E.max(1, keepdims=True)
    P0 = E / E.sum(1, keepdims=True)
    cand = np.argsort(-P0, 1)[:, :M]

    # ---- 3. sanity under three displays
    refs = {}
    Pnone = P0
    Prand = np.mean([display_probs(E, feed_weights(cand, np.broadcast_to(pm, (S, M)))) for pm in PERMS], 0)
    Pcf = display_probs(E, feed_weights(cand, np.broadcast_to(np.arange(M), (S, M))))
    print("\nDisplay          P(nearest)  avg price  mean leg  P(in candidate set)  largest share  smallest share")
    for name, P in [('none', Pnone), ('random_feed', Prand), ('customer_first', Pcf)]:
        shares = P.mean(0)
        r = dict(p_nearest=float(P[idx, near].mean()), avg_price=float((P @ p).mean()),
                 mean_leg=float((P * D).sum(1).mean()),
                 p_candidates=float(np.take_along_axis(P, cand, 1).sum(1).mean()),
                 shares=dict(zip(ids, shares.tolist())))
        refs[name] = r
        print(f"{name:15}  {r['p_nearest']:.3f}       ${r['avg_price']:.2f}    {r['mean_leg']:.3f}     "
              f"{r['p_candidates']:.3f}               {shares.max():.3f}          {shares.min():.3f}")
    out['references'] = refs
    print("\nDemand shares, no display:   " + " ".join(f"{i}:{s:.3f}" for i, s in zip(ids, Pnone.mean(0))))
    print("Is the nearest always a candidate? share of customers:",
          f"{np.mean([near[i] in cand[i] for i in range(S)]):.3f}")

    # ---- 4. offline frontier
    rng = np.random.default_rng(2026)
    drivers = rng.uniform(0, AREA, (S, 3, 2))
    pickup = np.linalg.norm(drivers[:, :, None, :] - R[None, None, :, :], axis=3).min(1)
    lams = [0.0, 0.01, 0.02, 0.035, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0, 3.0, 1000.0]
    Wperm = [feed_weights(cand, np.broadcast_to(pm, (S, M))) for pm in PERMS]
    Pperm = [display_probs(E, W) for W in Wperm]
    frontier = {}
    for branch, c in [('queued', D), ('idle3', D + pickup)]:
        base = outcomes(Prand, p, D, c)
        cfo = outcomes(Pcf, p, D, c)
        rows = []
        for lam in lams:
            v = lam * p[None, :] - c
            vc = np.take_along_axis(v, cand, 1)
            Pg = display_probs(E, feed_weights(cand, np.argsort(-vc, 1)))
            vals = np.stack([(Pp * v).sum(1) for Pp in Pperm], 1)
            best = vals.argmax(1)
            Pa = np.stack(Pperm, 0)[best, idx]
            og, oa = outcomes(Pg, p, D, c), outcomes(Pa, p, D, c)
            top_agree = float(np.mean(np.argsort(-vc, 1)[:, 0] == PERMS[best][:, 0]))
            full_agree = float(np.mean(np.all(np.argsort(-vc, 1) == PERMS[best], 1)))
            rows.append(dict(lam=lam, greedy=og, aware=oa, top_agree=top_agree, full_agree=full_agree))
        frontier[branch] = dict(random=base, customer_first=cfo, rows=rows)
        print(f"\nOffline frontier, {branch}: change vs random feed (revenue $/order, fleet km/order)")
        print(f"  customer-first: {cfo['revenue']-base['revenue']:+.3f} $  {cfo['fleet_km']-base['fleet_km']:+.3f} km")
        print(f"  {'lambda':>7} | {'greedy $':>9} {'km':>7} | {'aware $':>9} {'km':>7} | top-1 agree  full agree")
        for r in rows:
            print(f"  {r['lam']:7g} | {r['greedy']['revenue']-base['revenue']:+9.3f} {r['greedy']['fleet_km']-base['fleet_km']:+7.3f} | "
                  f"{r['aware']['revenue']-base['revenue']:+9.3f} {r['aware']['fleet_km']-base['fleet_km']:+7.3f} |    {r['top_agree']:.2f}        {r['full_agree']:.2f}")
    out['frontier'] = frontier
    os.makedirs(os.path.join(HERE, 'results'), exist_ok=True)
    with open(CALIBRATION_FILE, 'w') as f:
        json.dump(out, f, indent=1)
    print(f"\nwrote {CALIBRATION_FILE}")


if __name__ == '__main__':
    main()
