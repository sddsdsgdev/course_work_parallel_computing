"""Deterministic synthetic English corpus; default: 10,000 files, exactly 2 GiB.

The corpus is suitable for repeatable performance experiments, not for evaluating
natural-language retrieval quality. Existing nonmatching datasets are not deleted.
"""
import argparse
import json
import random
import time
from pathlib import Path

TOPICS = {
    'parallel': 'Parallel computing distributes computation across processor cores. Worker threads process tasks from a bounded queue. A thread pool improves throughput without creating a new thread for each job. Synchronization protects shared memory. A mutex prevents a race condition while sharding reduces contention. Speedup depends on the serial fraction and memory bandwidth.',
    'learning': 'Machine learning uses training data to fit predictive models. Neural networks learn representations with gradient descent. Artificial intelligence includes classification, regression and natural language processing. A language model predicts tokens and generates relevant synonyms. Evaluation measures precision, recall and generalization on unseen examples.',
    'database': 'A database organizes persistent records into tables. Transactions provide atomicity, consistency, isolation and durability. An inverted index maps terms to posting lists. Query optimization chooses efficient access paths. Keyword search retrieves matching documents. BM25 ranking estimates document relevance using term frequency and document length.',
    'network': 'A computer network connects clients and servers through communication protocols. HTTP transports request and response messages. WebSocket streams events over a persistent bidirectional connection. A REST API returns structured JSON data. Docker Compose starts containers and manages service dependencies. Network latency influences response time.',
    'garden': 'Gardening produces flowers, vegetables and fruit. An orchard grows apple trees under sunlight. Healthy soil and regular irrigation help roots absorb water and nutrients. Farmers harvest crops during the growing season. Apples, bananas and oranges provide vitamins. Compost improves the quality of garden soil.',
    'space': 'Astronomy studies stars, planets and distant galaxies. A telescope gathers light from celestial objects. Space exploration uses satellites and robotic spacecraft. Gravity determines planetary orbits. Scientists observe the atmosphere and surface of Mars. Spectroscopy reveals the chemical composition of stars.',
    'energy': 'Renewable energy comes from sunlight, wind and moving water. Solar panels convert radiation into electrical power. Wind turbines generate electricity for the power grid. Batteries store energy and balance variable demand. Engineers improve efficiency and reduce carbon emissions. Sustainable infrastructure supports environmental protection.',
    'medicine': 'Medical research studies health and disease. Clinical trials evaluate treatment outcomes with controlled experiments. Hospitals provide patient care and preventive screening. Nutrition, exercise and sleep influence wellbeing. Researchers analyze biological samples and statistical evidence. Public health programs monitor infection and vaccination rates.',
}

def generate(directory, documents, total_bytes, seed):
    if documents < 1 or total_bytes < documents * 512:
        raise ValueError('Need at least one document and 512 bytes per document')
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / 'manifest.json'
    settings = {'documents': documents, 'total_bytes': total_bytes, 'seed': seed, 'synthetic': True, 'language': 'English'}
    if any(directory.glob('*.txt')):
        if manifest_path.exists() and all(json.loads(manifest_path.read_text()).get(k) == v for k, v in settings.items()):
            files = list(directory.glob('*.txt'))
            if len(files) == documents and sum(p.stat().st_size for p in files) == total_bytes:
                print('Dataset already exists and size/count match.', flush=True)
                return
        raise RuntimeError(f'{directory} already contains a different/incomplete corpus; choose another directory')
    started = time.perf_counter()
    rng = random.Random(seed)
    topics = list(TOPICS)
    actual = 0
    for index in range(documents):
        topic = topics[index % len(topics)]
        target = total_bytes // documents + (index < total_bytes % documents)
        title = f'Document {index:05d}. Research notes about {topic}.\n'
        paragraphs = [TOPICS[topic]]
        for _ in range(3):
            if rng.random() < 0.35:
                paragraphs.append(TOPICS[rng.choice(topics)])
            else:
                paragraphs.append(TOPICS[topic])
        paragraphs.append(f'This experimental report presents method {index % 97}, observations and comparative results.\n')
        block = ('\n'.join(paragraphs) + '\n').encode('ascii')
        prefix = title.encode('ascii')
        content = prefix + (block * ((target - len(prefix)) // len(block) + 1))[:target - len(prefix)]
        (directory / f'doc-{index:05d}-{topic}.txt').write_bytes(content)
        actual += len(content)
        if (index + 1) % max(1, documents // 10) == 0:
            print(f'{index + 1}/{documents}: {actual / 1024**2:.1f} MiB', flush=True)
    settings.update({'topics': topics, 'generation_seconds': round(time.perf_counter() - started, 3)})
    manifest_path.write_text(json.dumps(settings, indent=2), encoding='utf-8')
    print(f'Ready: {documents} files; {actual} bytes ({actual / 1024**3:.3f} GiB)', flush=True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'data/generated')
    parser.add_argument('--documents', type=int, default=10000)
    parser.add_argument('--gib', type=float, default=2.0)
    parser.add_argument('--seed', type=int, default=2026)
    args = parser.parse_args()
    generate(args.output, args.documents, round(args.gib * 1024**3), args.seed)
