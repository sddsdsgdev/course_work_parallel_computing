"""Run real C++ executables against a deterministic mock Ollama HTTP service.
The mock verifies protocol behavior; it is not a neural model or a production fallback.
"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from ws_client import exchange

ROOT = Path(__file__).resolve().parents[1]

class MockOllama(BaseHTTPRequestHandler):
    failing = False
    calls = []
    def log_message(self, *_): pass
    def reply(self, status, value):
        content = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    def do_GET(self):
        self.reply(200, {'models': []})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        type(self).calls.append((self.path, body))
        if type(self).failing:
            self.reply(503, {'error': 'intentional test outage'})
        else:
            self.reply(200, {'response': json.dumps({'terms': ['threads', 'concurrent']})})

def main():
    parser = argparse.ArgumentParser()
    suffix = '.exe' if os.name == 'nt' else ''
    parser.add_argument('--server', type=Path, default=ROOT / f'build/search_server{suffix}')
    parser.add_argument('--cli', type=Path, default=ROOT / f'build/search{suffix}')
    args = parser.parse_args()
    mock = ThreadingHTTPServer(('127.0.0.1', 0), MockOllama)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    env = dict(os.environ, PORT='18080', DATA_DIR=str(ROOT / 'data/sample'), WEB_DIR=str(ROOT / 'web'),
               OLLAMA_URL=f'http://127.0.0.1:{mock.server_port}', AUTO_INDEX='0', HTTP_THREADS='8')
    output = ROOT / 'results'
    output.mkdir(exist_ok=True)
    log = (output / 'integration-server.log').open('w', encoding='utf-8')
    process = subprocess.Popen([str(args.server.resolve())], cwd=ROOT, env=env, stdout=log, stderr=log)
    base = 'http://127.0.0.1:18080'
    checks = []
    def check(name, condition):
        if not condition: raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)
    def request(path, body=None, raw=None):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)
    try:
        for _ in range(100):
            if process.poll() is not None: raise RuntimeError('Server exited: ' + (output / 'integration-server.log').read_text())
            try:
                status, health = request('/api/health')
                break
            except (OSError, urllib.error.URLError): time.sleep(0.1)
        else: raise RuntimeError('Server did not become ready')
        check('health contract', status == 200 and health == {'status': 'ok', 'ollama': True})
        check('stats before build', request('/api/stats')[1]['documents'] == 0)
        check('search before build returns 409', request('/api/search', {'query': 'parallel', 'mode': 'keyword'})[0] == 409)
        status, built = request('/api/index', {'threads': 1})
        check('index contract', status == 200 and built['documents_indexed'] == 6 and built['time_ms'] > 0)
        check('stats after build', request('/api/stats')[1]['documents'] == 6)
        for threads in [0, -1, 65, 1.5, '4', True, None]:
            check(f'invalid threads rejected: {threads!r}', request('/api/index', {'threads': threads})[0] == 400)
        check('malformed JSON rejected', request('/api/search', raw=b'{bad')[0] == 400)
        check('invalid mode rejected', request('/api/search', {'query': 'parallel', 'mode': 'semantic'})[0] == 400)
        check('empty normalized query rejected', request('/api/search', {'query': '123', 'mode': 'keyword'})[0] == 400)
        check('oversized query rejected', request('/api/search', {'query': 'a' * 3000, 'mode': 'keyword'})[0] == 400)
        status, before = request('/api/search', {'query': 'PARALLEL', 'mode': 'keyword'})
        check('keyword ranking and snippet contract', status == 200 and before['results'][0]['doc_id'] == '01-parallel.txt'
              and all(set(r) == {'doc_id', 'score', 'snippet'} for r in before['results']))
        check('unknown word returns empty array', request('/api/search', {'query': 'zzzzunknown', 'mode': 'keyword'})[1]['results'] == [])
        request('/api/index', {'threads': 8})
        after = request('/api/search', {'query': 'parallel', 'mode': 'keyword'})[1]
        check('parallel rebuild preserves ranking', before['results'] == after['results'])
        with ThreadPoolExecutor(max_workers=16) as pool:
            answers = list(pool.map(lambda _: request('/api/search', {'query': 'database', 'mode': 'keyword'}), range(80)))
        check('80 concurrent HTTP searches', all(code == 200 and value['results'][0]['doc_id'] == '04-database.txt' for code, value in answers))
        messages = exchange(base, {'query': 'parallel'})
        check('WebSocket stages in contract order', [m['stage'] for m in messages] == ['query_expansion', 'keyword_search', 'done'])
        check('LLM output merged with original keywords', messages[0]['data']['used_llm'] and 'parallel' in messages[0]['data']['expanded_terms'] and 'threads' in messages[0]['data']['expanded_terms'])
        path, body = MockOllama.calls[-1]
        check('Ollama generate API contract', path == '/api/generate' and body['stream'] is False and body['format'] == 'json')
        MockOllama.failing = True
        fallback = exchange(base, {'query': 'parallel'})
        check('Ollama failure is explicit and search continues', fallback[0]['data']['used_llm'] is False and 'warning' in fallback[0]['data'] and fallback[-1]['stage'] == 'done')
        check('invalid WebSocket query returns error', exchange(base, {'query': 42})[0]['stage'] == 'error')
        check('binary WebSocket input rejected', exchange(base, b'hello', binary=True)[0]['stage'] == 'error')
        cli = subprocess.run([str(args.cli.resolve()), '--url', base, '--json', 'database'], capture_output=True, text=True, timeout=30)
        check('native CLI retrieves JSON results', cli.returncode == 0 and json.loads(cli.stdout)['results'][0]['doc_id'] == '04-database.txt')
        cases = []
        for query, expected in [('parallel', '01-parallel.txt'), ('database', '04-database.txt'),
                                ('apple', '06-gardening.txt'), ('neural', '03-machine-learning.txt'),
                                ('websocket', '05-network.txt'), ('zzzzunknown', '(empty)')]:
            value = request('/api/search', {'query': query, 'mode': 'keyword'})[1]
            actual = value['results'][0]['doc_id'] if value['results'] else '(empty)'
            check('search case: ' + query, actual == expected)
            cases.append({'query': query, 'expected': expected, 'actual': actual, 'status': 'PASS'})
        with (output / 'search_cases.csv').open('w', newline='', encoding='utf-8') as file:
            writer = csv.DictWriter(file, fieldnames=['query', 'expected', 'actual', 'status'])
            writer.writeheader(); writer.writerows(cases)
        for path, expected in [('/', 'Parallel Search'), ('/app.js', 'WebSocket'), ('/style.css', '--green')]:
            with urllib.request.urlopen(base + path) as result:
                check('web asset ' + path, expected in result.read().decode())
        record = {'status': 'passed', 'checks': checks, 'count': len(checks), 'ollama': 'deterministic HTTP mock, not a model',
                  'server': str(args.server), 'dataset': 'data/sample (6 documents)', 'platform': sys.platform}
        (output / 'integration.json').write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding='utf-8')
        print(f'All {len(checks)} integration checks passed.', flush=True)
    finally:
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait()
        mock.shutdown()
        log.close()

if __name__ == '__main__':
    main()
