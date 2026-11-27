"""Verify the running server with a real Ollama, not the test mock."""
import argparse
import json
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from ws_client import exchange

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8080')
    parser.add_argument('--ollama', default='http://127.0.0.1:11434')
    parser.add_argument('--query', default='parallel computing')
    parser.add_argument('--output', type=Path, default=ROOT / 'results/real_llm.json')
    args = parser.parse_args()
    with urllib.request.urlopen(args.ollama + '/api/version', timeout=5) as response:
        version = json.load(response)
    with urllib.request.urlopen(args.ollama + '/api/tags', timeout=5) as response:
        tags = json.load(response)
    started = time.perf_counter()
    messages = exchange(args.url, {'query': args.query})
    if [m['stage'] for m in messages] != ['query_expansion', 'keyword_search', 'done']:
        raise RuntimeError(f'Unexpected stages: {messages}')
    if not messages[0]['data']['used_llm']:
        raise RuntimeError(f'Real model did not expand the query: {messages[0]}')
    if not messages[1]['data']['results']:
        raise RuntimeError('Expanded search produced no results')
    record = {'status': 'passed', 'ollama': version, 'models': tags, 'query': args.query,
              'total_time_ms': (time.perf_counter() - started) * 1000, 'messages': messages}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding='utf-8')
    print('REAL LLM PASS:', messages[0]['data'], flush=True)

if __name__ == '__main__': main()
