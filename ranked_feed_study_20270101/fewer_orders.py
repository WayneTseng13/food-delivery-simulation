"""
How much of the change in fulfilment time comes only from having fewer orders?

Choice-aware feeds lose some customers, and fewer orders alone make deliveries faster. Here
customer-first is run with fewer arriving customers, so that it gets as many orders as
choice-aware did at each theta. Then, for every theta,

    total change = effect of fewer orders  (customer-first with fewer customers - customer-first)
                 + effect of which restaurants are chosen  (the rest)

Needs the results of main_study.py. Run: python ranked_feed_study_20270101/fewer_orders.py run <low|high>
                                then: python ranked_feed_study_20270101/fewer_orders.py table
"""
import csv
import os
import sys
from multiprocessing import Pool

import main_analysis
import main_study
import metrics
import settings as s

FOLDER = os.path.join(s.RESULTS, 'fewer_orders')
MAIN = os.path.join(s.RESULTS, 'main')
Q = s.MAIN_Q


def run(task):
    load, theta, interval, replication = task
    config = s.make_config('customer_first', Q, s.COURIER_INTERVALS[load])
    config.mean_order_inter_arrival_time = interval
    row = dict(load=load, q=Q, mode='fewer_orders', theta=theta, replication=replication)
    row.update(metrics.summarise(metrics.run_replication(config, replication, main_study.DURATION),
                                 main_study.WARMUP))
    return row


def run_load(load):
    data = main_analysis.load_results(MAIN)
    replications = data.index.get_level_values('replication').nunique()
    first = main_analysis.column(data, load, Q, 'customer_first', 0.0, 'conversion').mean()
    tasks = []
    for theta in s.THETAS:
        aware = main_analysis.column(data, load, Q, 'choice_aware', theta, 'conversion').mean()
        tasks += [(load, theta, s.ORDER_INTERVAL * first / aware, r) for r in range(replications)]
    with Pool(4) as pool:
        rows = pool.map(run, tasks, chunksize=1)
    os.makedirs(FOLDER, exist_ok=True)
    with open(os.path.join(FOLDER, f'{load}.csv'), 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def table():
    data, fewer = main_analysis.load_results(MAIN), main_analysis.load_results(FOLDER)
    cell, column = main_analysis.cell, main_analysis.column
    out = [f'Change in minutes against customer-first, q = {Q}. "orders" checks that the number of orders matches.',
           f'{"load":5s} {"theta":>5s} {"orders":>13s} ' + ' '.join(
               f'{x:>16s}' for x in ('total change', 'fewer orders', 'restaurants', 'rest.: wait', 'rest.: travel'))]
    for load in s.COURIER_INTERVALS:
        for theta in s.THETAS:
            def get(frame, mode, t, name):
                return column(frame, load, Q, mode, t, name)
            orders = [(get(f, m, theta, 'conversion') * get(f, m, theta, 'arrivals')).mean()
                      for f, m in ((data, 'choice_aware'), (fewer, 'fewer_orders'))]
            first = get(data, 'customer_first', 0.0, 'fulfilment')
            aware, less = get(data, 'choice_aware', theta, 'fulfilment'), get(fewer, 'fewer_orders', theta, 'fulfilment')
            parts = [aware - first, less - first, aware - less]
            parts += [get(data, 'choice_aware', theta, n) - get(fewer, 'fewer_orders', theta, n) for n in ('wait', 'travel')]
            out.append(f'{load:5s} {theta:5.2f} {orders[0]:6.0f}/{orders[1]:6.0f} ' + ' '.join(cell(x) for x in parts))
    return '\n'.join(out)


if __name__ == '__main__':
    if sys.argv[1] == 'run':
        run_load(sys.argv[2])
    else:
        text = table()
        print(text)
        with open(os.path.join(s.RESULTS, 'fewer_orders_table.txt'), 'w') as f:
            f.write(text + '\n')
