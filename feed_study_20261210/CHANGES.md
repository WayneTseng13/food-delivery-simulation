# Code Changes: Minimal Feed-Curation Model (Dec 2026)

Branch `feed-curation-minimal`, created from `choice-aware-curation` at commit `9ba7eed`.

## Summary

The simulator gains three switchable features, all **off by default**:
1. **Restaurant prices.**
2. **A price term in customer choice.**
3. **A ranked feed:** the platform orders the customer's most relevant restaurants, and position multiplies a restaurant's choice odds.

With the defaults (no prices, `customer_price_sensitivity = 0`, `feed_policy = None`) the simulator reproduces earlier results **bit-for-bit**. This was verified on four existing configurations (U, O-greedy, O-aware, Blend-aware), 2 replications each: every per-replication summary statistic is identical before and after the change.

## Changed files

| File | Change |
|---|---|
| `delivery_sim/entities/restaurant.py` | New optional attribute `price` (default `None`). `__str__` shows it. |
| `delivery_sim/entities/order.py` | New optional fields: `restaurant_price` (price of the restaurant ordered from) and `feed_decision` (the feed policy's record for this order, including `chosen_position`). |
| `delivery_sim/utils/customer_choice_model.py` | New optional `price_sensitivity` (γ) in the constructor: utility gets −γ·price. New optional `display_weights` argument on `choice_probabilities` and `select`: utility gets + ln w. New helper `utilities()`. Each term is only added when switched on, so the distance-only arithmetic is unchanged. Raises an error if γ > 0 but a restaurant has no price. |
| `delivery_sim/simulation/configuration.py` | `OperationalConfig` gains `customer_price_sensitivity` (default 0.0), `feed_policy` (None / 'random' / 'customer_first' / 'greedy' / 'aware'), `feed_lambda` (default 0.0) and `feed_position_weights` (default (2.0, 1.5, 1.25, 1.125)), all validated. A feed and the single-slot `curation_policy` cannot both be set. `__str__` updated. |
| `delivery_sim/simulation/rng_manager.py` | New stream `feed_ordering` (seed offset +7). Used only by the random feed. Adding it changes no existing stream's seed. |
| `delivery_sim/simulation/simulation_runner.py` | Builds a `FeedPolicy` when `feed_policy` is set and passes it to `OrderArrivalService`. `run_context` records `feed_policy`. |
| `delivery_sim/services/order_arrival_service.py` | Accepts `feed_policy`. When set, each arrival calls `feed_policy.rank()` for display weights and passes them to the choice model's single selection draw. Stamps `restaurant_price` and `feed_decision` (with `chosen_position`) on each order. The choice model receives `customer_price_sensitivity` from the config. |

## New files

| File | Purpose |
|---|---|
| `delivery_sim/utils/restaurant_pricing.py` | `evenly_spaced_prices` and `assign_evenly_spaced_prices`: prices evenly spaced between a low and a high value, assigned to restaurants by a permutation from a dedicated seeded generator. The location stream and the seed-42 layout are untouched. |
| `delivery_sim/utils/feed_policy.py` | `FeedPolicy` (modes random / customer_first / greedy / aware) and `fleet_cost` (identical to `CurationPolicy._cost_of`; a test asserts this). Candidates = the customer's M most likely restaurants with no display effects, where M = number of position weights. The aware mode checks all M! orders exactly. Only the random mode consumes randomness, from its own stream. |
| `tests/unit/feed/test_feed_model.py`, `tests/unit/feed/__init__.py` | 20 tests: choice formula with price and display weights; unit weights = no weights; γ = 0 reproduces the distance-only model; missing price raises; seeded prices; fleet cost = `CurationPolicy._cost_of`; candidate set and customer-first order; greedy at λ = 0 sorts by distance when no driver is idle; aware = best of all 24 orders (four λ / idle cases × 25 customers); non-random modes never touch the ordering stream and the random mode produces all 24 orders; config validation; end-to-end short runs for every mode. |
| `feed_study_20261210/feed_common.py` | All study parameters in one place: layout, prices, behavioural anchors, γ, position weights, load levels, run length, seeds. |
| `feed_study_20261210/feed_calibration.py` | Offline calibration: β for the 40% label, sanity checks under three displays, offline frontier used to choose λ. Writes `results/calibration_results.json`. |
| `feed_study_20261210/feed_study.py` | The simulation study: 26 cells × N paired replications. Writes `results/feed_study_results_r{N}.pkl`. |
| `feed_study_20261210/feed_analysis.py` | Gate check, tables, paired comparisons, frontier, matched-revenue bootstrap, figures (`results/frontier_r100.png`, `results/operational_r100.png`). |
| `feed_study_20261210/feed_robustness_price_seed.py` | Robustness check: a different price-to-restaurant assignment (seed 2), β recalibrated, key cells, 50 replications. |
| `feed_study_20261210/results/` | Calibration JSON, per-replication summaries (pickle), analysis text, figures, robustness output. |
| `feed_study_20261210/CHANGES.md` | This file. |

## Test suite status

The pre-existing suite already had failures before these changes: 140 passed, 20 failed, 31 errors, from tests that import names no longer in the code (for example `PairCreatedEvent`, `create_priority_scorer`). After the changes, every pre-existing test has the same outcome, and the 20 new tests pass. The comparison was done test by test with `pytest -rA`.

## How to reproduce

```bash
pip install -r requirements.txt
python -m pytest tests/unit/feed -q              # 20 tests
cd feed_study_20261210
python feed_calibration.py                       # about 3 s; writes results/calibration_results.json
python feed_study.py 100                         # about 30 min on 2 cores
python feed_analysis.py 100                      # tables + figures in results/
python feed_robustness_price_seed.py 50          # about 7 min
```

## Follow-up experiments (Dec 10, second commit)

Study scripts only; no change to `delivery_sim/`.

| File | Purpose |
|---|---|
| `feed_load_stress.py` | Load stress test. `probe` mode: a few reps at several ratios to find where the system stops being stable. `study` mode: 8 feed policies at a chosen ratio. `anchor` mode: no-position-effect and customer-first at other ratios, for the supply-equivalence comparison. Run length and warm-up are set with `STRESS_DURATION` / `STRESS_WARMUP` (6000 / 1000 used). Adds stability diagnostics: backlog growth, backlog at the end, undelivered share, throughput. |
| `feed_load_stress_analysis.py` | Paired comparisons at ratio 16 and the supply-equivalence estimate. |
| `feed_price_sweep.py` | Price-sensitivity sweep: 50 / 73 / 85 / 95% choose the $10-cheaper option; beta recalibrated to 40% nearest at each level. `offline` and `sim` modes. The 73% level reuses replications 1-20 of the main study (identical seeds). |
| `feed_price_sweep_analysis.py` | Paired comparisons by price level and load. |

```bash
cd feed_study_20261210
STRESS_DURATION=6000 STRESS_WARMUP=1000 python feed_load_stress.py probe 3 12 14 16 18   # about 12 min
STRESS_DURATION=6000 STRESS_WARMUP=1000 python feed_load_stress.py study 20 16           # about 65 min
STRESS_DURATION=6000 STRESS_WARMUP=1000 python feed_load_stress.py anchor 20 14 15       # about 17 min
python feed_load_stress_analysis.py
python feed_price_sweep.py offline
python feed_price_sweep.py sim 20                                                        # about 9 min
python feed_price_sweep_analysis.py
```

## Applying these changes to your own clone

Either file applies on top of `choice-aware-curation` at `9ba7eed`:

```bash
git checkout choice-aware-curation
git fetch /path/to/feed-curation-minimal.bundle feed-curation-minimal:feed-curation-minimal
git checkout feed-curation-minimal
# or, as a patch:
git checkout -b feed-curation-minimal && git am 0001-Add-minimal-feed-curation-model-*.patch
```
