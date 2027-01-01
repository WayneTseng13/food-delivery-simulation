"""Runs one replication and summarises it over customers who arrive after the warm-up."""
import numpy as np

import settings as s
from delivery_sim.simulation.configuration import ExperimentConfig
from delivery_sim.simulation.simulation_runner import SimulationRunner
from delivery_sim.utils.location_utils import calculate_distance


def run_replication(config, replication, duration):
    # One replication on its own. The random streams are seeded with
    # master seed + 10000 * replication, so this equals replication number
    # `replication` of one long experiment, and replications can run in parallel.
    experiment = ExperimentConfig(duration, 1, s.MASTER_SEED + 10000 * replication)
    return SimulationRunner(s.build_infrastructure()).run_experiment(config, experiment)[0]


def courier_km(orders):
    """Real km driven for these delivered orders; a pair is one trip, counted once."""
    solo = sum(o.delivery_time - o.assignment_time for o in orders if o.pair is None)
    ends = {}
    for o in orders:
        if o.pair is not None:
            start, end = ends.get(o.pair.pair_id, (o.assignment_time, o.delivery_time))
            ends[o.pair.pair_id] = (start, max(end, o.delivery_time))
    return s.DRIVER_SPEED * (solo + sum(end - start for start, end in ends.values()))


def summarise(result, warmup):
    end = result['run_context']['simulation_duration']
    all_orders = result['repositories']['order'].find_all()
    orders = [o for o in all_orders if o.arrival_time >= warmup]
    lost = [l for l in result['lost_arrivals'] if l['arrival_time'] >= warmup]
    done = [o for o in orders if o.delivery_time is not None]
    arrivals = len(orders) + len(lost)
    steering = [x.feed_decision['steering_share'] for x in orders] + \
               [l['feed_decision']['steering_share'] for l in lost]
    idle = [o.arrival_state == 'immediate' for o in orders] + \
           [l['arrival_state'] == 'immediate' for l in lost]

    # unassigned orders, minute by minute (includes orders from the warm-up)
    grid = np.arange(warmup, end, 1.0)
    arrived = np.sort([o.arrival_time for o in all_orders])
    assigned = np.sort([o.assignment_time for o in all_orders if o.assignment_time is not None])
    backlog = np.searchsorted(arrived, grid, 'right') - np.searchsorted(assigned, grid, 'right')
    snapshots = [x for x in result['system_snapshots'] if x['timestamp'] >= warmup]

    return {
        'arrivals': arrivals,
        'conversion': len(orders) / arrivals,
        'revenue': sum(o.restaurant_price for o in orders) / arrivals,
        # closeness score of the chosen restaurant as the platform saw it at arrival; 0 if the
        # customer left. Platform value at any theta is then
        # (1 - theta) * closeness + theta * 100 * revenue / highest price
        'closeness': sum(o.feed_decision['closeness'][o.origin_restaurant_id]
                         for o in orders) / arrivals,
        'price': np.mean([o.restaurant_price for o in orders]),
        'distance': np.mean([calculate_distance(o.restaurant_location, o.customer_location)
                             for o in orders]),
        'steering': np.mean(steering),
        'fulfilment': np.mean([o.delivery_time - o.arrival_time for o in done]),
        'courier_km': courier_km(done) / len(done),
        'wait': np.mean([o.assignment_time - o.arrival_time for o in done]),
        'travel': np.mean([o.delivery_time - o.assignment_time for o in done]),
        'pickup_time': np.mean([o.pickup_time - o.assignment_time for o in done]),
        'bundled': np.mean([o.pair is not None for o in done]),
        'delivered': len(done) / len(orders),
        'idle_seen': np.mean(idle),
        'utilisation': np.mean([x['driver_utilization'] for x in snapshots]),
        'couriers': np.mean([x['active_drivers'] for x in snapshots]),
        'backlog': backlog.mean(),
        'backlog_slope': np.polyfit(grid, backlog, 1)[0],
        'backlog_end': int(backlog[-1]),
    }


def solo_pickups(result, warmup):
    """(restaurant id, real pickup km) of single orders that arrived when no courier was idle."""
    return [(o.origin_restaurant_id, (o.pickup_time - o.assignment_time) * s.DRIVER_SPEED)
            for o in result['repositories']['order'].find_all()
            if o.arrival_time >= warmup and o.pair is None and o.pickup_time is not None
            and o.arrival_state == 'queued']
