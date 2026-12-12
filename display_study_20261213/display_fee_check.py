"""
Offline check: what if each order also earns a fixed amount f (a delivery fee or
per-order margin) on top of the price-proportional commission? Then a lost order
costs more, and the revenue-oriented assortment should hide less.

Value-based policy with v_j = price_j + f - rho * leg_j; revenue per arrival
counts price + f. Central behaviour (90% conversion, epsilon 0.1), queued case.

    python display_fee_check.py   -> results/display_fee_check.txt
"""
import numpy as np

from display_common import BETA, GAMMA, CONVERSION_TARGET, EPSILON, RESULTS, load_calibration
from display_calibration import setup

R, p, C, D = setup()
E = np.exp(-BETA * D - GAMMA * p)
e0 = np.exp(load_calibration()['u0'][str(CONVERSION_TARGET)])
eps = EPSILON
lines = []
for f in (0.0, 5.0, 10.0):
    pf = p + f
    full_conv = (E.sum(1) / (E.sum(1) + e0))
    full_rev = ((E * pf).sum(1) / (E.sum(1) + e0)).mean()
    for rho in (0.0, 2.0, 4.0):
        V = pf[None, :] - rho * D
        order = np.argsort(-V, axis=1)
        Es, Vs = np.take_along_axis(E, order, 1), np.take_along_axis(V, order, 1)
        num = eps * (E * V).sum(1)[:, None] + (1 - eps) * np.cumsum(Es * Vs, 1)
        den = eps * E.sum(1)[:, None] + (1 - eps) * np.cumsum(Es, 1) + e0
        k = (num / den).argmax(1)
        W = np.full(E.shape, eps)
        for i in range(len(E)):
            W[i, order[i, :k[i] + 1]] = 1.0
        X = E * W
        conv = X.sum(1) / (X.sum(1) + e0)
        rev = ((X * pf).sum(1) / (X.sum(1) + e0)).mean()
        km = ((X * D).sum(1) / (X.sum(1) + e0)).mean()
        lines.append(f"f={f:4.1f} rho={rho:3.1f}: shown {k.mean() + 1:4.1f}, conversion {conv.mean():.3f} "
                     f"(full {full_conv.mean():.3f}), revenue/arrival {rev:6.2f} (full {full_rev:6.2f}, "
                     f"{100 * (rev / full_rev - 1):+.1f}%), fleet km/arrival {km:.2f}")
txt = '\n'.join(lines)
print(txt)
open(f'{RESULTS}/display_fee_check.txt', 'w').write(txt + '\n')
