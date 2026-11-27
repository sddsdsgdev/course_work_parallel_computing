FROM debian:bookworm-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ cmake ninja-build python3 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /source
COPY scripts/fetch_dependencies.py scripts/fetch_dependencies.py
RUN python3 scripts/fetch_dependencies.py
COPY CMakeLists.txt ./
COPY include include
COPY src src
COPY tests tests
COPY data/sample data/sample
RUN cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build -j 2 \
    && ctest --test-dir build --output-on-failure

FROM debian:bookworm-slim AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libstdc++6 ca-certificates curl && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 search
WORKDIR /app
COPY --from=builder /source/build/search_server /app/search_server
COPY --from=builder /source/build/search /app/search
COPY web /app/web
COPY data/sample /app/data/sample
ENV DATA_DIR=/app/data/sample WEB_DIR=/app/web PORT=8080 BIND_ADDRESS=0.0.0.0
USER search
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=120s \
    CMD curl --fail --silent http://127.0.0.1:8080/api/health || exit 1
CMD ["/app/search_server"]
