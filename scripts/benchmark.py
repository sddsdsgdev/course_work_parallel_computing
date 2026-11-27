"""Measure a running server. Results are measured, never fabricated.
Index: three shuffled warm-cache trials per worker count. Search: closed-loop
HTTP keyword workload; excludes LLM latency and includes client/network overhead.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import os
from pathlib import Path
import platform
import random
import statistics
import threading
import time
import urllib.request

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8080')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'results')
    parser.add_argument('--threads', type=int, nargs='+', default=[1, 2, 4, 8, 16])
    parser.add_argument('--clients', type=int, nargs='+', default=[1, 2, 4, 8, 16])
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--seconds', type=float, default=4)
    args = parser.parse_args()
    if args.repeats < 1 or args.seconds <= 0: raise ValueError('Positive repeats and seconds required')
    args.output.mkdir(parents=True, exist_ok=True)
    def request(path, body=None):
        req = urllib.request.Request(args.url + path, data=json.dumps(body).encode() if body else None,
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=600) as response: return json.load(response)
    initial = request('/api/stats')
    print(f"Benchmark: {initial['documents']} documents, {initial['bytes']} bytes", flush=True)
    # Warm input and code caches before collecting the timed trials.
    request('/api/index', {'threads': args.threads[0]})
    index_rows = []
    schedule = [(repeat, threads) for repeat in range(args.repeats) for threads in args.threads]
    random.Random(2026).shuffle(schedule)
    for repeat, threads in schedule:
        result = request('/api/index', {'threads': threads})
        row = {'repeat': repeat + 1, 'threads': threads, 'time_ms': result['time_ms'], 'documents': result['documents_indexed']}
        index_rows.append(row)
        print(f"index threads={threads} trial={repeat+1}: {result['time_ms']:.2f} ms", flush=True)
    def write_csv(name, rows):
        with (args.output / name).open('w', newline='', encoding='utf-8') as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    write_csv('index_trials.csv', index_rows)
    baseline = statistics.median(r['time_ms'] for r in index_rows if r['threads'] == args.threads[0])
    aggregates = []
    for threads in args.threads:
        values = [r['time_ms'] for r in index_rows if r['threads'] == threads]
        median = statistics.median(values)
        aggregates.append({'threads': threads, 'median_ms': median, 'min_ms': min(values), 'max_ms': max(values), 'speedup': baseline / median})
    write_csv('index_summary.csv', aggregates)
    queries = ['parallel computing', 'machine learning', 'database', 'network', 'apple', 'energy', 'space']
    search_rows = []
    for clients in args.clients:
        for query in queries: request('/api/search', {'query': query, 'mode': 'keyword'})
        barrier = threading.Barrier(clients + 1)
        deadline = [0.0]
        def client(worker):
            barrier.wait()
            latencies = []
            errors = 0
            i = worker
            while time.perf_counter() < deadline[0]:
                started = time.perf_counter()
                try:
                    result = request('/api/search', {'query': queries[i % len(queries)], 'mode': 'keyword'})
                    if not result['results']: raise RuntimeError('Expected a match')
                    latencies.append((time.perf_counter() - started) * 1000)
                except Exception: errors += 1
                i += 1
            return latencies, errors
        with ThreadPoolExecutor(max_workers=clients) as pool:
            jobs = [pool.submit(client, i) for i in range(clients)]
            started = time.perf_counter(); deadline[0] = started + args.seconds; barrier.wait()
            completed = [job.result() for job in jobs]
            elapsed = time.perf_counter() - started
        latencies = sorted(value for values, _ in completed for value in values)
        errors = sum(errors for _, errors in completed)
        if not latencies or errors: raise RuntimeError(f'Invalid benchmark: {errors} errors, {len(latencies)} successes')
        row = {'clients': clients, 'requests': len(latencies), 'seconds': elapsed, 'throughput_rps': len(latencies) / elapsed,
               'median_latency_ms': statistics.median(latencies), 'p95_latency_ms': latencies[int((len(latencies)-1) * 0.95)], 'errors': errors}
        search_rows.append(row)
        print(f"search clients={clients}: {row['throughput_rps']:.2f} requests/s, errors={errors}", flush=True)
    write_csv('search_summary.csv', search_rows)
    meta = {'platform': platform.platform(), 'cpu': platform.processor(), 'logical_cpus': os.cpu_count(),
            'python': platform.python_version(), 'dataset': initial, 'index_repeats': args.repeats,
            'search_seconds_per_concurrency': args.seconds, 'queries': queries,
            'index_conditions': 'shuffled trials, warm OS file cache; server-side steady_clock timings',
            'search_conditions': 'closed-loop Python urllib HTTP clients on same host; keyword only, no LLM; includes HTTP and snippet I/O',
            'ollama_in_throughput': False}
    (args.output / 'environment.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print('Benchmark results saved.', flush=True)

if __name__ == '__main__':
    main()
