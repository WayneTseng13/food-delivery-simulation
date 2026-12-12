# Code Changes: Display Control (Dec 2026)

Branch `claude/project-thread-d0cslt`, created from `feed-curation-minimal` at `bfe0976`.

## Summary

The simulator gains two switchable features, both **off by default**:

1. **Outside option.** A customer may decide not to order at all. Not ordering has a fixed utility `u0`, and the choice is made in the same logit draw as the restaurant choice. A customer who leaves creates no order; they are recorded as a *lost arrival*.
2. **Assortment control.** The platform decides which restaurants each customer is shown. A hidden restaurant keeps only a fraction ε (`hidden_visibility`) of its choice odds, because customers can still find it by searching. Two policies:
   - `radius`: show restaurants within *r* km, and always at least the nearest one. This is the delivery-radius rule used in practice.
   - `value`: show the set that maximizes the platform's expected value of the arrival, Σ P_j (price_j − ρ·fleet km_j). Under logit choice the best set is "value-ordered": every restaurant above a value threshold (Talluri and van Ryzin, 2004). The policy checks the N nested sets, so it finds the exact optimum.

With the defaults (`outside_option_utility=None`, `assortment_policy=None`), the simulator reproduces earlier results **bit-for-bit**. `display_study_20261213/regression_check.py` runs seven existing configurations, recording every order's full trajectory and every driver. The configurations are: uniform choice, distance choice, operational slot, aware blend slot, and random, greedy and aware feeds. Results are identical before and after the change.

## Changed files

| File | Change |
|---|---|
| `delivery_sim/utils/customer_choice_model.py` | New optional `outside_utility` (u0). New method `choice_probabilities_with_outside()`. With u0 set, `select()` makes one draw over restaurants plus "leave" and returns `None` if the customer leaves. A display weight of exactly 0 is now allowed (the restaurant can't be chosen). When `outside_utility` is None, the old code path runs unchanged. |
| `delivery_sim/simulation/configuration.py` | `OperationalConfig` gains `outside_option_utility` (None), `assortment_policy` (None / 'radius' / 'value'), `hidden_visibility` (0.1), `assortment_radius` and `assortment_fleet_price` (ρ, 0.0). All are validated. An assortment can't be combined with the slot or the feed. |
| `delivery_sim/services/order_arrival_service.py` | Accepts `assortment_policy`. A customer who leaves creates no `Order` and dispatches no event, and is appended to `lost_arrivals` with their time, location, arrival state and display record. Orders get a `display_decision` record. |
| `delivery_sim/entities/order.py` | New optional field `display_decision`. |
| `delivery_sim/simulation/simulation_runner.py` | Builds an `AssortmentPolicy` when configured. Replication results gain `lost_arrivals`, and `run_context` records `assortment_policy`. |

## New files

| File | Purpose |
|---|---|
| `delivery_sim/utils/assortment_policy.py` | `AssortmentPolicy` ('radius', 'value'). Uses no randomness. Its fleet cost is the same `fleet_cost` as `FeedPolicy`: nearest idle driver → restaurant → customer, or restaurant → customer when no driver is idle. |
| `tests/unit/display/test_display_model.py` | 16 tests: the outside-option formula; the outside option leaves the choice among restaurants unchanged (IIA); a zero weight can't be chosen; `None` on leaving; the old draw is unchanged when the option is off; the radius set; the value policy matches a brute-force search over all 255 sets; ρ = 0 shows the priciest first; config validation; end-to-end runs with lost arrivals. |
| `display_study_20261213/` | The study: `display_common.py` (settings and summaries), `display_calibration.py` (offline, choice level), `display_load_probe.py` (low and high load), `display_study.py` (main runs), `display_sensitivity.py`, `display_fee_check.py`, `display_analysis.py` (tables and figures), `regression_check.py`, and `results/`. |

## Test suite status

The pre-existing suite already had failures before these changes (stale imports such as `PairCreatedEvent`): 20 failed and 31 errors, unchanged. The 16 new tests pass. Run `python -m pytest tests --continue-on-collection-errors -q` to get 176 passed, 20 failed and 31 errors, against 160 passed before.

## Known limitations of the additions

- The value policy's model of the customer is the true model (a best case).
- The ordered feed (`FeedPolicy`) ignores the outside option when it ranks. Because all of its position weights are ≥ 1, switching on a feed also raises conversion. For that reason the feed is compared with assortment only offline, against a random order of the same feed.
- Lost arrivals are kept in a list on the service, not in a repository, and the analysis pipeline (`analysis_pipeline/`) does not read them. The study scripts compute their own summaries, as the Dec 10 feed study did.

## How to reproduce

```bash
pip install -r requirements.txt
python -m pytest tests/unit/display -q
cd display_study_20261213
python regression_check.py compare             # needs results/regression_baseline.pkl (made on bfe0976)
python display_calibration.py                  # seconds; writes results/display_calibration.json
python display_load_probe.py 5 5 6 7 8 9 10 11 12 13 14 15 16   # about 1 min on 4 cores
python display_study.py 20                     # about 6 min on 4 cores
python display_sensitivity.py                  # about 3 min
python display_fee_check.py
python display_analysis.py 20                  # tables and figures in results/
```
