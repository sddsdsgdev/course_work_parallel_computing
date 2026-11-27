'use strict';
const $ = (id) => document.getElementById(id);
let currentSocket = null;
const stages = ['stage-expansion', 'stage-search', 'stage-done'];

function message(text = '', error = false) {
  $('message').textContent = text;
  $('message').className = error ? 'error' : '';
}
function stage(index, complete = false) {
  stages.forEach((id, i) => { $(id).className = i < index || (i === index && complete) ? 'complete' : i === index ? 'active' : ''; });
}
async function api(path, body) {
  const response = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}
async function stats() {
  const data = await api('/api/stats');
  $('documents').textContent = data.documents.toLocaleString('uk-UA');
  $('build-time').textContent = `${Math.round(data.index_build_time_ms).toLocaleString('uk-UA')} мс`;
  $('index-detail').textContent = `${data.threads_used} потоків · ${(data.bytes / 1024 / 1024).toFixed(1)} MiB · ${data.vocabulary.toLocaleString('uk-UA')} слів`;
}
function renderResults(data) {
  $('results').replaceChildren();
  $('result-meta').textContent = `${data.results.length} результатів · ${data.time_ms.toFixed(1)} мс`;
  if (!data.results.length) {
    const p = document.createElement('p'); p.className = 'empty';
    p.textContent = 'Нічого не знайдено. Спробуй інші англійські слова.';
    $('results').append(p);
  }
  for (const result of data.results) {
    const article = document.createElement('article'); article.className = 'result';
    const top = document.createElement('div'); top.className = 'result-top';
    const title = document.createElement('h3'); title.textContent = result.doc_id;
    const score = document.createElement('span'); score.className = 'score'; score.textContent = `BM25 ${result.score.toFixed(3)}`;
    const snippet = document.createElement('p'); snippet.textContent = result.snippet;
    top.append(title, score); article.append(top, snippet); $('results').append(article);
  }
}
function expandedTerms(terms) {
  $('expanded-terms').replaceChildren(...terms.map(term => {
    const tag = document.createElement('span'); tag.textContent = term; return tag;
  }));
}
async function search(event) {
  event.preventDefault();
  const query = $('query').value.trim();
  if (!query) return;
  $('search-button').disabled = true;
  message(); expandedTerms([]); stage(0);
  try {
    if (!$('use-llm').checked) {
      stage(1);
      renderResults(await api('/api/search', {query, mode: 'keyword'}));
      stage(2, true); $('search-button').disabled = false;
      return;
    }
    message('Ollama добирає ключові слова. Перший запит може тривати довше.');
    await new Promise((resolve, reject) => {
      const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/search`);
      currentSocket = socket;
      let finished = false;
      const timer = setTimeout(() => { reject(new Error('Перевищено час очікування пошуку.')); socket.close(); }, 135000);
      socket.onopen = () => socket.send(JSON.stringify({query}));
      socket.onmessage = (event) => {
        try {
          const {stage: name, data} = JSON.parse(event.data);
          if (name === 'query_expansion') { stage(1); expandedTerms(data.expanded_terms); message(data.warning ? 'Ollama недоступна: пошук виконується за початковими словами.' : 'Запит розширено локальною моделлю.'); }
          else if (name === 'keyword_search') renderResults(data);
          else if (name === 'done') { finished = true; clearTimeout(timer); stage(2, true); socket.close(); resolve(); }
          else if (name === 'error') { finished = true; clearTimeout(timer); socket.close(); reject(new Error(data.error)); }
        } catch (error) { finished = true; clearTimeout(timer); socket.close(); reject(error); }
      };
      socket.onerror = () => { clearTimeout(timer); reject(new Error('Не вдалося підключитися через WebSocket.')); };
      socket.onclose = () => { clearTimeout(timer); if (!finished) reject(new Error('З’єднання пошуку перервано.')); };
    });
  } catch (error) { message(error.message, true); }
  finally { $('search-button').disabled = false; currentSocket = null; }
}
$('search-form').addEventListener('submit', search);
document.querySelectorAll('[data-query]').forEach(button => button.addEventListener('click', () => {
  if ($('search-button').disabled) return;
  $('query').value = button.dataset.query; $('search-form').requestSubmit();
}));
$('index-form').addEventListener('submit', async event => {
  event.preventDefault(); $('index-button').disabled = true;
  message('Будуємо новий індекс. Попередній залишається доступним для пошуку.');
  try {
    const result = await api('/api/index', {threads: Number($('threads').value)});
    message(`Проіндексовано ${result.documents_indexed} документів за ${result.time_ms.toFixed(1)} мс.`);
    await stats();
  } catch (error) { message(error.message, true); }
  finally { $('index-button').disabled = false; }
});
$('refresh').addEventListener('click', () => stats().catch(error => message(error.message, true)));
window.addEventListener('pagehide', () => currentSocket?.close());
stats().catch(error => message(error.message, true));
api('/api/health').then(data => {
  $('health').classList.add('ready');
  $('health').textContent = data.ollama ? 'Сервер і Ollama готові' : 'Сервер готовий · Ollama офлайн';
}).catch(() => { $('health').textContent = 'Сервер недоступний'; });
