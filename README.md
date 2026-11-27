# Parallel Search — курсовая на C++

Поисковая система по английским текстам: собственный потокобезопасный индекс,
собственный пул потоков, REST, WebSocket, Ollama, веб-страница и C++ CLI.
Основные исходники находятся в `include/` и `src/`.

## Открыть уже собранный проект на этом компьютере

1. Дважды нажми **START.cmd** в корне проекта.
2. Открой **http://127.0.0.1:8080**.
3. Введи английский запрос, например `parallel computing` или `AI`.
4. Для поиска без нейросети убери галочку «Розширити запит через Ollama».

Уже собраны `build/search_server.exe`, `build/search.exe`, `build/core_tests.exe`.
Для их запуска редактор и компилятор не нужны. `START.cmd` использует полный
датасет, если он есть, иначе шесть демонстрационных документов.
Если переносная Ollama есть в `.tools/ollama`, она запускается в фоне;
модели хранятся в `.tools/models`. Если сервер уже работает, второй не запускается.
Сервер поиска останавливается через Ctrl+C в его окне.

CLI из PowerShell:

```powershell
.\build\search.exe "parallel computing"
.\build\search.exe --json "database"
```

Каталоги `.tools/`, `.deps/`, `build/` и большой датасет не включаются в Git.
На другом компьютере используй Docker или инструкции сборки ниже.

## Запуск по требованиям задания — Docker Compose

Нужны Docker Engine с Compose v2 (на Windows — Docker Desktop в режиме Linux
containers), доступ к интернету для первой сборки/модели и свободная RAM.
Проект настроен на небольшую CPU-модель `qwen2.5:0.5b` (~400 MB).

```sh
docker compose up --build
```

Открой **http://localhost:8080**. Compose запускает Ollama, проверяет её готовность,
загружает модель отдельным одноразовым сервисом `model-init` и запускает сервер.
Следующие запуски используют сохранённую модель из named volume.
Для обычного последующего запуска достаточно `docker compose up`.
По умолчанию используется маленький `data/sample`, чтобы первый запуск был быстрым.

Для полного корпуса (в этой рабочей папке он уже создан):

```sh
python scripts/generate_dataset.py
```

Затем скопируй `.env.example` в `.env` и выполни `docker compose up --build`.
Будет подключён `data/generated`: **10 000 файлов, ровно 2 GiB** (2 147 483 648 байт).
Разночтение задания «1 или 2 ГБ» закрыто выбором большего объёма.
Генератор детерминированный, seed=2026. Он не удаляет существующие данные.

Проверить API / CLI внутри контейнера:

```sh
curl http://localhost:8080/api/health
docker compose exec server /app/search "parallel computing"
docker compose exec server /app/search --json "database"
docker compose down
```

**Статус проверки:** C++-приложение и настоящая Ollama проверены нативно на Windows.
Docker на исходном компьютере не установлен, поэтому запуск Compose здесь
не подтверждён. Конфигурация, Dockerfile и автоматическая Linux CI-проверка
подготовлены; это ограничение отражено и в протоколе.

## Сборка из исходников

### Linux: GCC / Clang

Нужны C++17, CMake >=3.20, Python >=3.9 и интернет для заголовочных библиотек.

```sh
sudo apt-get update
sudo apt-get install -y g++ cmake python3 ca-certificates
python3 scripts/fetch_dependencies.py
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 2
ctest --test-dir build --output-on-failure
./build/search_server
```

### Windows: MSVC / MinGW

```powershell
python scripts/fetch_dependencies.py
.\scripts\build_windows.ps1
.\build\Release\search_server.exe
```

MSVC размещает EXE в `build/Release`, а Ninja/MinGW — в `build`.
Команды запускай из корня проекта: оттуда читаются `web` и `data/sample`.

### Переносной Zig (использован для проверки на исходном ПК)

```powershell
python -m pip install --target .tools/python ziglang==0.13.0
python scripts/fetch_dependencies.py
.\scripts\build_windows.ps1 -Portable
```

Это локальная установка компилятора в проект. Скрипт устанавливает
`PS_PORTABLE_ZIG`, чтобы явно включить Win32-потоки Asio: Zig 0.13 не выставляет
ожидаемый библиотекой старый флаг `_MT`. На Linux/MSVC это исправление не нужно.

## Настройки сервера

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DATA_DIR` | `data/sample` | Корень `.txt`-корпуса, включая подкаталоги |
| `WEB_DIR` | `web` | HTML/CSS/JS |
| `PORT` | `8080` | Порт HTTP и WebSocket |
| `BIND_ADDRESS` | `127.0.0.1` | Адрес; внутри Docker задан `0.0.0.0` |
| `INDEX_THREADS` | `4` | Потоки начальной индексации, 1–64 |
| `HTTP_THREADS` | `16` | Потоки Crow, 2–128, включая принимающий поток |
| `AUTO_INDEX` | `1` | Автоматически построить индекс перед стартом |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Локальный HTTP-адрес Ollama |
| `OLLAMA_MODEL` | `qwen2.5:0.5b` | Модель для расширения запросов |

Compose дополнительно читает `DATA_PATH`, `SEARCH_PORT`, `OLLAMA_VERSION` из `.env`.
Для нативного сервера `.env` автоматически не читается: задавай переменные
через PowerShell `$env:DATA_DIR = "$PWD\data\generated"` или shell `export`.

## Фиксированный контракт API

| Запрос | JSON тела | Ответ |
|---|---|---|
| `GET /api/health` | — | `{"status":"ok","ollama":true}` |
| `POST /api/index` | `{"threads":4}` | `{"status":"ok","documents_indexed":10000,"time_ms":...}` |
| `POST /api/search` | `{"query":"database","mode":"keyword"}` | `{"results":[{"doc_id":"...","score":...,"snippet":"..."}],"time_ms":...}` |
| `GET /api/stats` | — | `{"documents":...,"index_build_time_ms":...,"threads_used":...}` + bytes/vocabulary/model |

Поиск — OR по нормализованным английским словам, ранжирование BM25,
максимум 10 результатов; равные оценки упорядочены по имени документа.
Однобуквенные токены, числа и слова длиннее 64 букв не индексируются.
`doc_id` — относительный путь внутри корпуса, включая `.txt`.
Фрагмент: до 240 символов из первых 8192 байт документа, по возможности
вокруг совпадения. Нельзя передать произвольный путь через API.

WebSocket: `ws://localhost:8080/ws/search`. Отправь `{"query":"AI"}`:

```json
{"stage":"query_expansion","data":{"original":"AI","expanded_terms":["ai","artificial","intelligence"],"used_llm":true,"time_ms":...}}
{"stage":"keyword_search","data":{"results":[...],"time_ms":...}}
{"stage":"done"}
```

REST `mode=keyword` не вызывает LLM; полный LLM-пайплайн используется в WebSocket.
При недоступной Ollama `used_llm=false`, есть `warning`, поиск продолжается
по исходным словам. Это явно показывается в UI. Ошибочный WebSocket-запрос
получает `stage=error`. Для REST: 400 — неверные данные, 409 — индекс ещё
не построен/идёт другая сборка, 500 — ошибка чтения или другая внутренняя ошибка.
`/api/health` проверяет доступность API Ollama, а не наличие загруженной модели.

## Собственные структуры и параллелизм

- `include/thread_pool.hpp`: кольцевая FIFO-очередь в `std::vector`, 256 мест,
  потоки `std::thread`, mutex, condition_variable, блокировка производителя при
  заполнении; исключения возвращаются через `future`.
- `include/index.hpp`: собственное FNV-1a хеширование, 64 шарда, 256 корзин на
  шард, цепочки и postings на `std::vector`. У шарда свой `shared_mutex`.
  Для локальных частот документа используется собственный `TermCounter`.
  `std::map`, `std::unordered_map`, готовые индексы и готовые пулы здесь не используются.
- Один job обрабатывает один документ. Метаданные документов заранее выделены,
  каждый worker изменяет только свой слот. Новый snapshot публикуется атомарно
  только после завершения всех задач. При ошибке остаётся предыдущий индекс.
- Crow обслуживает клиентов своим сетевым пулом. Он отделён от нашего пула
  индексации. LLM HTTP-вызов синхронный и занимает сетевой worker до 120 секунд;
  это ограничение производительности, а не неограниченный асинхронный сервис.

## Проверки и измерения

```sh
ctest --test-dir build --output-on-failure
python tests/integration.py
python scripts/verify_llm.py --query AI
python scripts/benchmark.py
python scripts/make_report.py
```

На Windows команды Python запускаются доступным `python.exe`; в этой сессии
использован Python из встроенного runtime Codex. В интеграционных тестах есть
детерминированная HTTP-заглушка Ollama; отдельный `verify_llm.py` проверяет
настоящую модель и требует `used_llm=true`. Заглушка в продукт не включена.

Файлы измерений находятся в `results/`: сырые прогоны индексации, медианы,
throughput, задержки, ошибки, сведения о системе, результаты тестов и LLM.
Индексация: три прогона для 1, 2, 4, 8, 16 потоков в перемешанном порядке,
прогретый файловый кеш ОС. Нагрузочный тест: по 4 секунды на 1, 2, 4, 8, 16
одновременных HTTP-клиентов; LLM в этот график не включена.
Клиент и сервер работают на одном компьютере. Эти значения описывают данный
стенд, включая Windows TCP и Python-клиент; их нельзя считать серверным пределом.

Для Linux-проверки гонок при наличии ThreadSanitizer:

```sh
cmake -S . -B build-tsan -DENABLE_TSAN=ON -DCMAKE_BUILD_TYPE=Debug
cmake --build build-tsan -j 2
ctest --test-dir build-tsan --output-on-failure
```

## Протокол и видео

- `output/pdf/protocol.pdf` — PDF для сдачи.
- `docs/protocol.html` — редактируемый исходник, открывается браузером.
- `docs/student.json` — ФИО, группа, ссылка на репозиторий; после заполнения
  запусти `python scripts/make_report.py`, чтобы обновить титульный лист PDF.
- `docs/uml/` — исходники PlantUML; `docs/figures/` — векторные рисунки и графики.
- `docs/PROMPTS.txt` — использованные пользовательские запросы и промпт Ollama.
- `docs/VIDEO.txt` — сценарий собственного видеообъяснения на 4–6 минут.

Для генерации отчёта нужны `reportlab` и шрифт с украинскими буквами:
`python -m pip install reportlab`. На Windows используются Arial/Times из
`C:/Windows/Fonts`; на Linux — DejaVu из `fonts-dejavu-core`.

## GitHub

Локальная история Git уже создана по этапам работы; большие данные, модели,
компилятор и бинарники исключены. Удалённый репозиторий пока не создан.
Создай пустой репозиторий на GitHub, затем выполни:

```sh
git remote add origin https://github.com/ТВОЙ_ЛОГИН/course_work_parallel_computing.git
git push -u origin HEAD
```

Впиши реальный URL в `docs/student.json` и пересобери протокол.
В `.github/workflows/ci.yml` подготовлены Linux-сборка, тесты и сборка Docker image.
Загрузка кода на GitHub и работа CI в этой сессии не выполнялись.
