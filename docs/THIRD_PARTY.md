# Third-party libraries

Only networking and JSON use third-party libraries. The inverted index,
hash buckets, postings, local term counter, task queue and thread pool are ours.

| Library | Version | License | Purpose |
|---|---|---|---|
| [Crow](https://github.com/CrowCpp/Crow/tree/v1.3.4) | 1.3.4 | BSD-3-Clause | HTTP and WebSocket server |
| [Asio](https://github.com/chriskohlhoff/asio/tree/asio-1-30-2) | 1.30.2 | BSL-1.0 | Network transport |
| [nlohmann/json](https://github.com/nlohmann/json/tree/v3.11.3) | 3.11.3 | MIT | JSON serialization |

`scripts/fetch_dependencies.py` verifies SHA-256 hashes. Crow and Asio license
files are included in the downloaded archives; json.hpp contains its license.
Tooling used locally (Zig, CMake, Ninja) is not required by the Docker image.
