"""Vector UML diagrams and measured charts, using ReportLab graphics."""
from pathlib import Path
import math
from reportlab.graphics.shapes import Drawing, Rect, Line, String, Polygon, Circle, Ellipse
from reportlab.graphics import renderSVG
from reportlab.lib import colors

INK = colors.HexColor('#243b36')
GREEN = colors.HexColor('#236e52')
PALE = colors.HexColor('#edf3ed')
MUTED = colors.HexColor('#718078')

def text(d, x, y, value, size=9, anchor='start', color=INK):
    d.add(String(x, y, value, fontName='Arial', fontSize=size, textAnchor=anchor, fillColor=color))

def arrow(d, x1, y1, x2, y2, label='', dashed=False):
    d.add(Line(x1, y1, x2, y2, strokeColor=GREEN, strokeWidth=1, strokeDashArray=[4, 3] if dashed else None))
    angle = math.atan2(y2-y1, x2-x1)
    points = [x2, y2]
    for delta in (-0.45, 0.45):
        points.extend([x2-7*math.cos(angle+delta), y2-7*math.sin(angle+delta)])
    d.add(Polygon(points, fillColor=GREEN, strokeColor=GREEN))
    if label: text(d, (x1+x2)/2, (y1+y2)/2+7, label, 8, 'middle')

def box(d, x, y, w, h, title, lines=()):
    d.add(Rect(x, y, w, h, rx=5, fillColor=PALE, strokeColor=GREEN, strokeWidth=.8))
    text(d, x+w/2, y+h-17, title, 10, 'middle')
    if lines:
        d.add(Line(x, y+h-25, x+w, y+h-25, strokeColor=GREEN, strokeWidth=.5))
        for i, line in enumerate(lines): text(d, x+10, y+h-41-i*14, line, 8)

def sequence(participants, messages):
    width = 500
    height = 95 + 43*len(messages)
    d = Drawing(width, height)
    positions = [48 + i * (width-96)/(len(participants)-1) for i in range(len(participants))]
    top = height-35
    for x, name in zip(positions, participants):
        d.add(Rect(x-43, top, 86, 26, fillColor=PALE, strokeColor=GREEN))
        text(d, x, top+9, name, 8, 'middle')
        d.add(Line(x, 15, x, top, strokeColor=MUTED, strokeDashArray=[4, 3]))
    for i, (source, target, label, reply) in enumerate(messages):
        y = top-30-i*43
        arrow(d, positions[source], y, positions[target], y, label, reply)
    return d

def make_figures(index_rows, search_rows, directory):
    directory.mkdir(parents=True, exist_ok=True)
    figures = {}
    d = Drawing(500, 310)
    d.add(Rect(100, 12, 380, 286, fillColor=None, strokeColor=MUTED))
    text(d, 290, 280, 'Parallel Search', 12, 'middle')
    d.add(Circle(40, 195, 10, fillColor=None, strokeColor=INK))
    d.add(Line(40, 185, 40, 150, strokeColor=INK))
    d.add(Line(19, 174, 61, 174, strokeColor=INK))
    d.add(Line(40, 150, 23, 128, strokeColor=INK)); d.add(Line(40, 150, 57, 128, strokeColor=INK))
    text(d, 40, 110, 'Користувач', 9, 'middle')
    cases = [(220, 235, 'Побудувати індекс'), (220, 172, 'Keyword-пошук'),
             (220, 109, 'LLM-пошук'), (220, 46, 'Переглянути стан')]
    for x, y, label in cases:
        d.add(Ellipse(x, y, 91, 22, fillColor=PALE, strokeColor=GREEN))
        text(d, x, y-3, label, 9, 'middle')
        d.add(Line(62, 168, x-91, y, strokeColor=MUTED))
    d.add(Rect(365, 78, 92, 57, fillColor=PALE, strokeColor=GREEN))
    text(d, 411, 110, 'Ollama', 10, 'middle'); text(d, 411, 95, '«external»', 8, 'middle')
    d.add(Line(311, 109, 365, 109, strokeColor=GREEN))
    figures['usecase'] = d

    d = Drawing(500, 395)
    box(d, 155, 302, 185, 80, 'SearchEngine', ['+ build(directory, threads)', '+ search(query, limit)', '- current: shared_ptr<Snapshot>'])
    box(d, 5, 172, 175, 90, 'ThreadPool', ['- queue: vector<Task>', '- workers: vector<thread>', '+ submit(), wait_idle()'])
    box(d, 265, 172, 220, 90, 'Snapshot', ['+ documents: vector<Document>', '+ index: InvertedIndex', '+ build_time_ms, threads, bytes'])
    box(d, 5, 20, 175, 93, 'TermCounter', ['- buckets: array<vector<Term>>', '+ add(word)', '+ each(visitor)'])
    box(d, 265, 20, 220, 108, 'InvertedIndex', ['- shards: array<Shard, 64>', '- buckets: array<vector<Entry>>', '- postings: vector<Posting>', '+ add(term, posting), lookup(term)'])
    arrow(d, 181, 302, 94, 262, 'build: uses')
    arrow(d, 316, 302, 375, 262, 'owns snapshot')
    arrow(d, 93, 172, 93, 113, 'tasks use')
    d.add(Polygon([375,172,370,164,375,156,380,164], fillColor=GREEN, strokeColor=GREEN))
    d.add(Line(375,156,375,128,strokeColor=GREEN))
    text(d, 386, 160, '1', 8); text(d, 386, 132, '1', 8)
    arrow(d, 180, 67, 265, 67, 'terms')
    figures['class'] = d

    figures['sequence-index'] = sequence(['Web / CLI', 'Server', 'SearchEngine', 'ThreadPool', 'Index'], [
        (0,1,'POST /api/index {threads}',False), (1,2,'build(data, threads)',False),
        (2,3,'submit(document tasks)',False), (3,4,'add(term, posting) [parallel]',False),
        (4,3,'shard lock -> update -> unlock',True), (3,2,'futures complete',True),
        (2,1,'atomic publish + statistics',True), (1,0,'200: documents_indexed, time_ms',True)])
    figures['sequence-keyword'] = sequence(['Web / CLI', 'Server', 'SearchEngine', 'Snapshot'], [
        (0,1,'POST /api/search: keyword',False), (1,2,'search(normalized query)',False),
        (2,3,'atomic_load(current)',False), (3,2,'postings + document lengths',True),
        (2,1,'BM25 top 10 + snippets',True), (1,0,'JSON: results, time_ms',True)])
    figures['sequence-expanded'] = sequence(['Web UI', 'Server', 'Ollama', 'SearchEngine'], [
        (0,1,'WS /ws/search: query',False), (1,2,'POST /api/generate',False),
        (2,1,'JSON terms / explicit failure',True), (1,0,'stage: query_expansion',True),
        (1,3,'search(original + expanded)',False), (3,1,'BM25 results',True),
        (1,0,'stage: keyword_search',True), (1,0,'stage: done',True)])
    figures['sequence-stats'] = sequence(['Web UI', 'Server', 'SearchEngine', 'Ollama'], [
        (0,1,'GET /api/stats',False), (1,2,'snapshot()',False), (2,1,'documents, time, threads',True),
        (1,0,'200: stats JSON',True), (0,1,'GET /api/health',False),
        (1,3,'GET /api/tags (2 s timeout)',False), (3,1,'availability',True), (1,0,'200: status, ollama',True)])
    d = Drawing(500, 330)
    box(d, 10, 237, 145, 70, '«client» Browser', ['HTML / CSS / JavaScript', 'REST + WebSocket'])
    box(d, 10, 128, 145, 65, '«client» CLI', ['C++ executable search', 'REST keyword search'])
    box(d, 230, 205, 255, 110, '«container» server', ['Crow HTTP workers + WebSocket', 'SearchEngine + own ThreadPool', 'Own sharded inverted index', '8080 (localhost port mapping)'])
    box(d, 230, 30, 150, 75, '«container» ollama', ['qwen2.5:0.5b', '/api/generate :11434', 'named volume: models'])
    box(d, 5, 12, 160, 65, '«host volume» corpus', ['*.txt, read-only mount', 'sample / generated (2 GiB)'])
    arrow(d, 155, 266, 230, 266, 'HTTP / WS')
    arrow(d, 155, 160, 230, 225, 'HTTP')
    arrow(d, 350, 205, 325, 105, 'HTTP /api/generate')
    arrow(d, 165, 45, 240, 205, 'read .txt')
    box(d, 387, 30, 108, 75, '«init» model-init', ['ollama pull', 'one-shot startup'])
    arrow(d, 440, 105, 440, 205, 'completed', True)
    figures['deployment'] = d

    # A vector chart with explicit axes, actual points and a zero baseline.
    def chart(rows, xkey, ykey, xlabel, ylabel, units, spread=None):
        d = Drawing(500, 300)
        left, bottom, width, height = 66, 48, 410, 217
        xmax = max(float(row[xkey]) for row in rows)
        ymax = max(float(row[spread[1]] if spread else row[ykey]) for row in rows) * 1.15
        arrow(d, left, bottom, left+width+4, bottom)
        arrow(d, left, bottom, left, bottom+height+8)
        for i in range(6):
            value = ymax * i / 5; y = bottom + height*i/5
            d.add(Line(left, y, left+width, y, strokeColor=colors.HexColor('#dfe5df'), strokeWidth=.5))
            text(d, left-9, y-3, f'{value / units:,.1f}', 9, 'end')
        points = []
        for row in rows:
            x = left + width*float(row[xkey])/xmax; y = bottom + height*float(row[ykey])/ymax
            points.append((x, y))
            text(d, x, bottom-17, str(row[xkey]), 9, 'middle')
            if spread:
                low = bottom + height*float(row[spread[0]])/ymax
                high = bottom + height*float(row[spread[1]])/ymax
                d.add(Line(x, low, x, high, strokeColor=GREEN, strokeWidth=1))
                d.add(Line(x-4, low, x+4, low, strokeColor=GREEN)); d.add(Line(x-4, high, x+4, high, strokeColor=GREEN))
        for a, b in zip(points, points[1:]): d.add(Line(*a, *b, strokeColor=GREEN, strokeWidth=2))
        for x, y in points: d.add(Circle(x, y, 3.2, fillColor=GREEN, strokeColor=GREEN))
        text(d, left, bottom+height+19, ylabel, 10)
        text(d, left+width/2, 9, xlabel, 10, 'middle')
        return d
    figures['index-chart'] = chart(index_rows, 'threads', 'median_ms', 'Кількість потоків', 'Час побудови індексу, с', 1000, ('min_ms', 'max_ms'))
    figures['throughput-chart'] = chart(search_rows, 'clients', 'throughput_rps', 'Одночасні клієнти', 'Пропускна здатність, запитів/с', 1)
    for name, drawing in figures.items(): renderSVG.drawToFile(drawing, str(directory / (name + '.svg')))
    return figures
