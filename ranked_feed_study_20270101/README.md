# Ranked feed study (v2), started 1 January 2027

The platform shows every restaurant in one ranked list. Slot m gets attention q^(m-1), the
customer may leave without ordering, and the platform ranks by a weighted score of closeness
and revenue. The design follows the thesis framing note and the calibration plan.

## What was added to the simulator

| File | Change |
|---|---|
| `delivery_sim/utils/ranked_feed_policy.py` | New. Platform score with theta, expected pickup, and four orderings: random, customer_first, greedy, choice_aware |
| `delivery_sim/utils/customer_choice_model.py` | Optional outside option u0 (the customer can leave) |
| `delivery_sim/services/order_arrival_service.py` | Records customers who leave in `lost_arrivals` |
| `delivery_sim/simulation/configuration.py` | `outside_option_utility`, `ranked_feed_policy`, `attention_decay` (q), `commercial_weight` (theta) |
| `delivery_sim/simulation/simulation_runner.py` | Builds the policy, returns `lost_arrivals` |

Everything is off by default. Only the outside option was taken over from PR #1; its
show/hide (assortment) code is not here.

## Scripts

| Script | Purpose |
|---|---|
| `settings.py` | All settled values, in one place |
| `offline.py` | Separate numpy version of the feed, used as a cross-check |
| `calibrate.py` | Checks that the values reproduce the stated behaviours, and solves u0 |
| `validate_feed.py` | Compares the feed inside the simulator with the offline version |
| `metrics.py` | Runs one replication and summarises it |
| `load_pilot.py` | Load pilot under customer-first, over a range of courier intervals |
| `stability_check.py` | Long runs at high load, and the precision for a given number of replications |

## Checks

- `python -m pytest tests/unit/ranked_feed`: choice-aware ordering equals brute force over all
  720 orders in 150 random cases, with and without idle couriers.
- `validate_feed.py`: every feed shown while no courier was idle equals the offline version.
- With the new options off, 18 runs of the older policies give exactly the same orders, times
  and snapshots as `feed-curation-minimal`.
- The older test suite has 20 failures and 31 errors on `feed-curation-minimal` already
  (outdated imports). They are the same ones here.

## Load pilot

One new courier every 7 minutes is low load and every 10 minutes is high load. Under
customer-first, couriers are busy 76 to 80% of the time at low load and 93 to 95% at high load,
depending on q. In 12,000-minute runs at high load the number of waiting orders goes up and down
but does not keep growing under random, customer-first, greedy (theta 1) or choice-aware (theta 1).
