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
| `greedy_offline.py` | Greedy against choice-aware at every theta, without the simulator |
| `curve_offline.py` | Steering, orders, revenue and trip length for six attention curves, without the simulator |
| `sensitivity_offline.py` | Offline screen of 21 changed assumptions or combinations and 200 random maps |
| `main_study.py` | The main runs. Saves one row per replication in `results/main/` |
| `main_analysis.py` | Turns those rows into the four tables of the main study |

## Main study design

Fixed on 1 January 2027, before any main run.

| Item | Value |
|---|---|
| Main study feeds | random, customer-first, and choice-aware at theta 0, 0.25, 0.5, 0.75, 1 (7 feeds) |
| Sub-study feed | greedy at theta 0.5, compared with customer-first and choice-aware at theta 0.5 |
| Attention curve q | 0.85 (chosen in advance for the later sensitivity check: 0.9 and 0.75). Other curves are compared offline (`curve_offline.py`) |
| Load | one new courier every 7 min (low) or 10 min (high) on average |
| Runs | 100 replications of 4,000 min, the first 1,000 min left out |
| Comparison | every feed sees the same customers and couriers, so differences are taken replication by replication |

Main study: 7 feeds x 2 loads = 14 settings. Sub-study: 2 more. The tables are:

1. Steering: how much choice each feed moves compared with customer-first (RQ1).
2. Trade-off: orders, revenue, courier km, fulfilment time (split into waiting and travel), price, distance and platform value against customer-first (RQ2).
3. Load: whether the change in fulfilment time is larger at high load than at low load.
4. Sub-study: customer-first to greedy, and greedy to choice-aware (RQ3).

Why greedy gets one theta: for a single customer choice-aware can never score below greedy, so only the
size of the gap is open. `greedy_offline.py` gives that size at every theta in seconds.

## Main results

Tables: `results/main_tables.txt`. Figures: `results/figure_trade_off.png`, `results/figure_time_split.png`.

`fewer_orders.py` was added after the main tables were seen (it had been announced before the runs as a
possible check). It runs customer-first with as many orders as each choice-aware feed gets, and so splits
the change in fulfilment time into fewer orders and different restaurants (`results/fewer_orders_table.txt`).
`travel_by_state.py` (exploratory) shows why travel savings are smaller at high load. `figures.py` draws both figures.

## Checks

- `python -m pytest tests/unit/ranked_feed`: choice-aware ordering equals brute force over all
  720 orders in 150 random cases, with and without idle couriers.
- `validate_feed.py`: every feed shown while no courier was idle equals the offline version.
- With the new options off, 18 runs of the older policies give exactly the same orders, times
  and snapshots as `feed-curation-minimal`.
- The older test suite has 20 failures and 31 errors on `feed-curation-minimal` already
  (outdated imports). They are the same ones here.

- `main_study.py` was tested with 2 very short replications per setting: all settings run, nothing
  is missing, and every feed sees the same number of arriving customers. `main_analysis.py` was
  tested on made-up data with known effects, and it returned them.

## Load pilot

One new courier every 7 minutes is low load and every 10 minutes is high load. Under
customer-first, couriers are busy 76 to 80% of the time at low load and 93 to 95% at high load,
depending on q. In 12,000-minute runs at high load the number of waiting orders goes up and down
but does not keep growing under random, customer-first, greedy (theta 1) or choice-aware (theta 1).
