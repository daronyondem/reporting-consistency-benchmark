"""Deterministic synthetic data and an independent SQLite correctness oracle."""

import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import random
import sqlite3

SEED = 20260928


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def rows(path):
    with gzip.open(path, 'rt', newline='') as f:
        yield from (tuple(map(int, row)) for row in csv.reader(f))


def write_rows(path, values):
    with Path(path).open('wb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding='utf-8', newline='') as text:
                csv.writer(text, lineterminator='\n').writerows(values)


def generate(directory, sales=1_000_000, customers=100_000, territories=100, seed=SEED):
    if sales < 1 or customers < 100 or territories < 2:
        raise ValueError('Need sales > 0, customers >= 100, territories >= 2')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    original = [(c, (c - 1) % territories + 1, 1) for c in range(1, customers + 1)]
    write_rows(directory / 'customers.csv.gz', original)
    order = list(range(1, customers + 1))
    random.Random(seed + 1).shuffle(order)
    changes_rng = random.Random(seed + 2)
    changes = [(c, ((c - 1) % territories + changes_rng.randrange(1, territories)) % territories + 1)
               for c in order[:customers // 10]]
    for pct in (1, 10):
        write_rows(directory / f'changes_{pct:02}.csv.gz', changes[:customers * pct // 100])

    def facts():
        rng = random.Random(seed + 3)
        hot = customers // 5
        for sale in range(1, sales + 1):
            customer = rng.randint(1, hot) if rng.random() < .8 else rng.randint(hot + 1, customers)
            yield sale, customer, rng.randrange(90), rng.randint(100, 100_000)

    write_rows(directory / 'sales.csv.gz', facts())
    probes = sorted({1, customers, changes[0][0], changes[-1][0]})
    cases = [{'name': 'territory_totals_90d', 'family': 'territory_totals'}]
    for territory in sorted({1, territories, original[changes[0][0] - 1][1], changes[0][1]}):
        cases.append({'name': f'portfolio_{territory}_30d', 'family': 'portfolio', 'territory': territory})
    for customer in probes:
        cases.append({'name': f'customer_{customer}_90d', 'family': 'customer', 'customer': customer})
    manifest = {
        'format_version': 1, 'seed': seed, 'sales': sales, 'customers': customers,
        'territories': territories, 'sale_day': '0..89, fixed 90-day window; 60..89 means last 30 days',
        'amount': 'integer cents, positive; no taxes, refunds, FX, or null values',
        'distribution': '80% of generated sales assigned to first 20% of customers; uniform within each group',
        'query_cases': cases,
        'files': {p.name: {'sha256': digest(p), 'bytes': p.stat().st_size}
                  for p in sorted(directory.glob('*.csv.gz'))},
    }
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def verify_files(directory):
    directory = Path(directory)
    manifest = json.loads((directory / 'manifest.json').read_text())
    for name, info in manifest['files'].items():
        if digest(directory / name) != info['sha256']:
            raise ValueError(f'Data checksum mismatch: {name}')
    return manifest


def query(case, sales='sales', customers='customers'):
    if case['family'] == 'territory_totals':
        return f'''SELECT c.territory_id, COUNT(*), SUM(s.revenue_cents)
FROM {sales} s INNER JOIN {customers} c ON s.customer_id = c.customer_id
WHERE s.sale_day >= 0 AND s.sale_day < 90
GROUP BY c.territory_id ORDER BY c.territory_id'''
    if case['family'] == 'portfolio':
        territory = int(case['territory'])
        return f'''SELECT s.customer_id, COUNT(*), SUM(s.revenue_cents) AS revenue
FROM {sales} s INNER JOIN {customers} c ON s.customer_id = c.customer_id
WHERE c.territory_id = {territory} AND s.sale_day >= 60 AND s.sale_day < 90
GROUP BY s.customer_id ORDER BY revenue DESC, s.customer_id ASC LIMIT 20'''
    if case['family'] == 'customer':
        customer = int(case['customer'])
        return f'''SELECT c.territory_id, s.sale_day, COUNT(*), SUM(s.revenue_cents)
FROM {sales} s INNER JOIN {customers} c ON s.customer_id = c.customer_id
WHERE s.customer_id = {customer} AND s.sale_day >= 0 AND s.sale_day < 90
GROUP BY c.territory_id, s.sale_day ORDER BY c.territory_id, s.sale_day'''
    raise ValueError('Unknown query family')


def normalize(values):
    return [[int(value) for value in row] for row in values]


def result_digest(values):
    return hashlib.sha256(json.dumps(normalize(values), separators=(',', ':')).encode()).hexdigest()


def oracle(directory):
    directory = Path(directory)
    manifest = verify_files(directory)
    # SQLite and ordinary updates are independent of cloud-specific SQL/version resolution.
    with sqlite3.connect(':memory:') as db:
        db.executescript('''CREATE TABLE sales(sale_id INTEGER PRIMARY KEY, customer_id INTEGER,
sale_day INTEGER, revenue_cents INTEGER);
CREATE TABLE customers(customer_id INTEGER PRIMARY KEY, territory_id INTEGER, version INTEGER);''')
        db.executemany('INSERT INTO sales VALUES (?,?,?,?)', rows(directory / 'sales.csv.gz'))
        db.executemany('INSERT INTO customers VALUES (?,?,?)', rows(directory / 'customers.csv.gz'))
        db.execute('CREATE INDEX customer_day ON sales(customer_id, sale_day)')
        db.commit()
        expected = {}
        for pct in (0, 1, 10):
            db.execute('SAVEPOINT mapping_state')
            if pct:
                db.executemany('UPDATE customers SET territory_id=? WHERE customer_id=?',
                               ((territory, customer) for customer, territory in rows(directory / f'changes_{pct:02}.csv.gz')))
            expected[str(pct)] = {case['name']: normalize(db.execute(query(case)).fetchall())
                                  for case in manifest['query_cases']}
            db.execute('ROLLBACK TO mapping_state')
            db.execute('RELEASE mapping_state')
        expected['fact_totals'] = normalize(db.execute('SELECT COUNT(*), SUM(revenue_cents) FROM sales').fetchall())
    return expected


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--sales', type=int, default=1_000_000)
    parser.add_argument('--customers', type=int, default=100_000)
    args = parser.parse_args()
    manifest = generate(args.output, args.sales, args.customers)
    expected = oracle(args.output)
    (args.output / 'expected.json').write_text(json.dumps(expected, indent=2) + '\n')
    print(json.dumps({'directory': str(args.output), 'sales': manifest['sales'],
                      'customers': manifest['customers'], 'query_cases': len(manifest['query_cases']),
                      'files': manifest['files']}, indent=2))
